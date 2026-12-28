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
from datetime import date

from .inputs import read_local
from .model import QUESTIONS, path_value

BASELINE_LIMIT = 1_048_576
WAIVER_KEYS = {"rule", "path", "fingerprint", "reason", "expires"}


def fingerprint(observation):
    """Stable identity for one observation, independent of line numbers."""
    material = "|".join((observation["rule"], observation["summary"],
                         str(observation["file_index"])))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def validate_waivers(values):
    if not isinstance(values, list) or not values:
        raise ValueError("Policy key 'waivers' must be a non-empty list of objects")
    result = []
    for item in values:
        if not isinstance(item, dict) or set(item) - WAIVER_KEYS:
            raise ValueError("Each waiver must be an object with rule, reason, expires "
                             "and optional path/fingerprint")
        rule, reason, expires = item.get("rule"), item.get("reason"), item.get("expires")
        if rule not in QUESTIONS:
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
        if fp is not None and not (isinstance(fp, str) and len(fp) == 16
                                   and all(c in "0123456789abcdef" for c in fp)):
            raise ValueError("Waiver fingerprint must be 16 lowercase hex characters")
        if path is None and fp is None:
            raise ValueError("Each waiver needs a path and/or a fingerprint; "
                             "rule-wide waivers are not supported")
        result.append(dict(rule=rule, path=path, fingerprint=fp,
                           reason=reason.strip(), expires=expiry.isoformat()))
    return tuple(result)


def load_baseline(path):
    """Read a baseline JSON file: {"schema": ..., "fingerprints": [...]} or a bare list."""
    raw = read_local(path, BASELINE_LIMIT)
    if len(raw) > BASELINE_LIMIT:
        raise ValueError("Baseline file exceeds size limit")
    data = json.loads(raw.decode("utf-8"))
    prints = data.get("fingerprints") if isinstance(data, dict) else data
    if not isinstance(prints, list) or not all(
            isinstance(p, str) and len(p) == 16
            and all(c in "0123456789abcdef" for c in p) for p in prints):
        raise ValueError("Baseline must list 16-character hex fingerprints")
    return tuple(sorted(set(prints)))


def baseline_document(observations):
    return {"schema": "biostat-baseline/1",
            "fingerprints": sorted({fingerprint(o) for o in observations})}


def apply_suppression(observations, labels, waivers=(), baseline=(), today=None):
    """Split observations into (kept, suppressed, expired_waivers).

    ``labels`` maps file_index to the repository-relative path from the diff,
    used only for waiver path matching; paths are not copied into the report.
    """
    today = today or date.today()
    active, expired = [], []
    for waiver in waivers:
        (expired if date.fromisoformat(waiver["expires"]) < today else active).append(waiver)
    known = set(baseline)
    kept, suppressed = [], []
    for observation in observations:
        fp = fingerprint(observation)
        observation = {**observation, "fingerprint": fp}
        match = next((w for w in active
                      if w["rule"] == observation["rule"]
                      and (w["fingerprint"] is None or w["fingerprint"] == fp)
                      and (w["path"] is None
                           or w["path"] == labels.get(observation["file_index"]))), None)
        if match:
            suppressed.append({**observation, "suppressed_by": "waiver",
                               "waiver_reason": match["reason"],
                               "waiver_expires": match["expires"]})
        elif fp in known:
            suppressed.append({**observation, "suppressed_by": "baseline"})
        else:
            kept.append(observation)
    return kept, suppressed, expired
