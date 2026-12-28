"""Reviewer waivers with expiry, and baseline fingerprints for known findings.

Waivers live in the trusted policy file. Each waiver names one rule, an
optional repository-relative path and/or observation fingerprint, a reason
and an expiry date. Expired waivers stop applying and are reported, so a
suppression can never silently become permanent.

A baseline file records fingerprints of already-reviewed observations; only
observations whose fingerprint is not in the baseline are reported as new.
"""
import hashlib
import json
from collections import Counter
from datetime import date
from decimal import Decimal

from .inputs import read_local
from .model import QUESTIONS, path_value

BASELINE_LIMIT = 1_048_576
WAIVER_KEYS = {"rule", "path", "fingerprint", "reason", "expires"}


SCHEMA = "biostat-baseline/2"


def valid_id(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _stable(value):
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=lambda v: json.dumps(v, default=_stable, sort_keys=True))
    raise TypeError("Unsupported finding identity")


def identity(label, observation, old, new, lines):
    """Bind the finding to the actual file, operands, values and statement anchors."""
    def side(fact, anchor, source):
        if not fact:
            return None
        start, text = source
        i = anchor - start if anchor is not None else -1
        key = fact.key
        # Test titles are frequently outside a short diff. Bind testthat
        # and R join findings to the exact site and operands, excluding
        # synthetic wrapper titles. Moving a site requires a fresh review.
        if fact.rule in ("BSA-01", "BSA-02", "BSA-03", "BSA-13") and key and isinstance(key[0], tuple):
            key = (anchor, *key[1:])
        return [fact.rule, key, fact.value, text[i] if 0 <= i < len(text) else None]

    data = [SCHEMA, label, observation["rule"], observation["status"], observation["summary"],
            side(old, observation["old_line"], lines[0]), side(new, observation["new_line"], lines[1])]
    return hashlib.sha256(json.dumps(data, default=_stable, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def fingerprint(observation):
    fp = observation.get("fingerprint")
    if not valid_id(fp):
        raise ValueError("A current, source-bound review fingerprint is required")
    return fp


def validate_waivers(values):
    if not isinstance(values, list) or not values:
        raise ValueError("Policy key 'waivers' must be a non-empty list of objects")
    result = []
    for item in values:
        if not isinstance(item, dict) or set(item) - WAIVER_KEYS:
            raise ValueError("Each waiver must be an object with rule, reason, expires "
                             "and optional path/fingerprint")
        rule, reason, expires = item.get("rule"), item.get("reason"), item.get("expires")
        if not isinstance(rule, str) or rule not in QUESTIONS or not rule.startswith("BSA-"):
            raise ValueError(f"Waiver rule must be one of {sorted(QUESTIONS)}")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Each waiver needs a non-empty reason")
        try:
            expiry = date.fromisoformat(expires)
        except (TypeError, ValueError):
            raise ValueError("Each waiver needs an ISO expiry date (YYYY-MM-DD)") from None
        path = item.get("path")
        if path is not None and path_value(path) != path:
            raise ValueError("Waiver path must be a repository-relative POSIX path")
        fp = item.get("fingerprint")
        if fp is not None and not valid_id(fp):
            raise ValueError("Review the finding again and use a v2 fingerprint")
        if path is None and fp is None:
            raise ValueError("Each waiver needs a path and/or a fingerprint; "
                             "rule-wide waivers are not supported")
        result.append(dict(rule=rule, path=path, fingerprint=fp,
                           reason=reason.strip(), expires=expiry.isoformat()))
    return tuple(result)


def load_baseline(path):
    """Reject old or ambiguous identities rather than broadening suppressions."""
    from .policy import _unique_object
    raw = read_local(path, BASELINE_LIMIT)
    if len(raw) > BASELINE_LIMIT:
        raise ValueError("Baseline file exceeds size limit")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if (not isinstance(data, dict) or set(data) != {"schema", "fingerprints"}
            or data["schema"] != SCHEMA or not isinstance(data["fingerprints"], list)
            or not all(map(valid_id, data["fingerprints"]))):
        raise ValueError("Re-review findings before creating a v2 baseline")
    return tuple(sorted(data["fingerprints"]))


def baseline_document(observations):
    # Keep multiplicity. Missing evidence cannot be accepted into a baseline.
    ids = [fingerprint(o) for o in observations if o["status"] == "review"]
    return {"schema": SCHEMA, "fingerprints": sorted(ids)}


def apply_suppression(observations, labels, waivers=(), baseline=(), today=None):
    """Each reviewed instance consumes at most one matching approval."""
    today = today or date.today()
    active, expired = [], []
    for waiver in waivers:
        if date.fromisoformat(waiver["expires"]) < today:
            expired.append(dict(rule=waiver["rule"], expires=waiver["expires"]))
        else:
            active.append(waiver)
    if not all(map(valid_id, baseline)):
        raise ValueError("Unsupported baseline identity")
    known = Counter(baseline)
    kept, suppressed = [], []
    # A path-only waiver is deliberately broad, but never covers missing evidence.
    active.sort(key=lambda w: (w["fingerprint"] is None, w["path"] is None))
    for observation in observations:
        if observation["status"] != "review":
            kept.append(observation)
            continue
        fp = fingerprint(observation)
        match = next((w for w in active
                      if w["rule"] == observation["rule"]
                      and (w["fingerprint"] is None or w["fingerprint"] == fp)
                      and (w["path"] is None
                           or w["path"] == labels.get(observation["file_index"]))), None)
        if match:
            if known[fp]:
                known[fp] -= 1
            if match["fingerprint"] is not None:
                active.remove(match)
            suppressed.append({**observation, "suppressed_by": "waiver",
                               "waiver_reason": match["reason"], "waiver_expires": match["expires"]})
        elif known[fp]:
            known[fp] -= 1
            suppressed.append({**observation, "suppressed_by": "baseline"})
        else:
            kept.append(observation)
    return kept, suppressed, expired
