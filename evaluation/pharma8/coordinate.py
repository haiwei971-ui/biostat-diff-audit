"""Offline two-reader reconciliation. Python standard library only. No network."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata

MANIFEST = "c1f45e3367e563824dbcf13be964c5d13bbb2c68e53591543fa424fed65e4115"
ASSIGNMENTS = "7e132ed7d86063db96d5aee66719c2bdce4e558fe0604d81023a4f91fb8eac71"
PREDICTIONS = "d7251857c5001f5163c7aa7de3b44f72363c77f8141d5e4f73da72f7d7df3af3"
CASES = tuple(f"P8-{n:03d}" for n in range(1, 51))
RULES = tuple(f"BSA-{k:02d}" for k in range(1, 20) if k not in (4, 6, 8, 15))
VALUES = ("review", "quiet", "context")
LIMIT = 8 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "Duplicate field")
        result[name] = value
    return result


def read(path, pin=None):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= LIMIT, "Expected a bounded regular file")
    with path.open("rb") as file:
        require(os.path.samestat(info, os.fstat(file.fileno())), "File changed while opening")
        data = file.read(LIMIT + 1)
    require(len(data) == info.st_size, "Unexpected length")
    sha = digest(data)
    require(pin is None or pin == sha, "Digest mismatch")
    return json.loads(data.decode("utf8"), object_pairs_hook=unique), sha


def write(path, value):
    data = encode(value)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
    read(path, digest(data))
    return digest(data)


def assignments(folder):
    key, _ = read(folder / "key.json", ASSIGNMENTS)
    require(key["manifest"] == MANIFEST, "Wrong round")
    tokens = set()
    for role in "ABC":
        require(sorted(key[role].values()) == list(CASES) and not tokens.intersection(key[role]),
                "Unexpected assignments")
        tokens.update(key[role])
    return key


def ballot(doc, role, mapping, expected):
    require(isinstance(doc, dict) and set(doc) == {"schema", "role", "manifest", "reviewer", "complete", "decisions"}
            and doc["schema"] == "P8-v1" and doc["role"] == role and doc["manifest"] == MANIFEST
            and doc["complete"] is True, "Wrong round, draft or role")
    code = doc["reviewer"]
    require(isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_-]{3,32}", code), "Invalid reviewer code")
    decisions = doc["decisions"]
    require(isinstance(decisions, list) and len(decisions) == len(expected), "Incomplete ballot")
    answers = {}
    for item in decisions:
        require(isinstance(item, dict) and set(item) == {"token", "labels", "seconds", "reason"}, "Invalid row")
        case = mapping.get(item["token"])
        require(case in expected and case not in answers, "Unknown or repeated token")
        require(type(item["seconds"]) is int and 1 <= item["seconds"] <= 604800, "Invalid review time")
        require(isinstance(item["reason"], str) and 1 <= len(item["reason"].strip()) <= 2000, "Missing rationale")
        labels = item["labels"]
        require(isinstance(labels, dict) and set(labels) == set(RULES)
                and all(x in VALUES for x in labels.values()), "All 15 explicit rule labels required")
        answers[case] = labels
    require(set(answers) == expected, "Incomplete ballot")
    return answers, unicodedata.normalize("NFKC", code).casefold()


def patch_label(row):
    if "review" in row.values():
        return "review"
    return "context" if "context" in row.values() else "quiet"


def reconcile(a, b, c=None):
    disputed = {case for case in CASES if a[case] != b[case]}
    if c is not None:
        require(set(c) == disputed, "Adjudication must cover exactly the disputed patches")
    summary = dict(patches=len(CASES), patch_agreement=sum(patch_label(a[i]) == patch_label(b[i]) for i in CASES),
                   all_rules_agree=len(CASES)-len(disputed), disputed=len(disputed),
                   rule_agreement=sum(a[i][k] == b[i][k] for i in CASES for k in RULES),
                   rule_decisions=len(CASES)*len(RULES))
    if disputed and c is None:
        return summary, None, disputed
    rows = {case: {rule: a[case][rule] if a[case][rule] == b[case][rule] else c[case][rule]
                   for rule in RULES} for case in CASES}
    return summary, rows, disputed


def collect(folder, key, command):
    names = {f"Harvey-P8-{role}-final.json": role for role in "ABC"}
    existing = set()
    for p in folder.iterdir():
        name = p.name.lower()
        if name.startswith("harvey-p8-") and "-final" in name and name.endswith(".json"):
            require(p.name in names, "Ambiguous final names. Preserve copies in another directory")
            existing.add(names[p.name])
    answers, ids, hashes = {}, set(), {}
    disputed = set()
    for role in "ABC":
        if role not in existing:
            continue
        if role == "C":
            require(len(answers) == 2, "Premature adjudication")
            _, _, disputed = reconcile(answers["A"], answers["B"])
            require(disputed, "No disputes for C")
        doc, hashes[role] = read(folder / f"Harvey-P8-{role}-final.json")
        answers[role], ident = ballot(doc, role, key[role], disputed if role == "C" else set(CASES))
        require(ident not in ids, "Independent reviewer codes required")
        ids.add(ident)
    if not {"A", "B"} <= existing:
        require(command == "status", "Both independent final ballots required")
        return dict(state="awaiting_independent_returns", missing=sorted({"A", "B"}-existing)), None
    summary, labels, disputes = reconcile(answers["A"], answers["B"], answers.get("C"))
    if labels is None:
        require(command in ("status", "disputes"), "Adjudication required")
        if command == "disputes":
            request = dict(manifest=MANIFEST, tokens=[t for t, i in key["C"].items() if i in disputes])
            write(folder / "P8-disputes.json", request)
        return dict(state="awaiting_adjudication", disputed=len(disputes)), None
    lock = dict(manifest=MANIFEST, assignment_sha256=ASSIGNMENTS, final_sha256=hashes,
                initial=summary, labels=labels, independence_attested=True)
    return dict(state="ready_to_lock", **summary), lock


def rates(gold, predicted):
    c = Counter(tp=0, fp=0, fn=0, tn=0, excluded=0)
    require(set(gold) == set(predicted) == set(CASES), "Denominator changed")
    for i in CASES:
        if gold[i] == "context":
            c["excluded"] += 1
        elif gold[i] == "review":
            c["tp" if predicted[i] else "fn"] += 1
        else:
            c["fp" if predicted[i] else "tn"] += 1
    tp, fp, fn, tn = (c[n] for n in ("tp", "fp", "fn", "tn"))

    def ratio(a, b):
        return round(a/b, 6) if b else None

    return dict(c, assessed=tp+fp+fn+tn, precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                f1=ratio(2*tp, 2*tp+fp+fn), miss_rate=ratio(fn, tp+fn), false_positive_rate=ratio(fp, fp+tn))


def score(lock, predictions):
    require([r["id"] for r in predictions] == list(CASES), "Unexpected prediction order")
    gold = lock["labels"]
    output = dict(manifest=MANIFEST, initial=lock["initial"], predictions_sha256=PREDICTIONS)
    for mode in ("short", "whole"):
        require(all(r[mode] is not None for r in predictions), "Scanner stopped. Do not score as quiet")
        flags = {r["id"]: {o["rule"] for o in r[mode]["observations"] if o["status"] == "review"}
                 for r in predictions}
        require(all(codes <= set(RULES) for codes in flags.values()), "Unexpected rule")
        output[mode] = dict(
            patch=rates({i: patch_label(gold[i]) for i in CASES}, {i: bool(flags[i]) for i in CASES}),
            by_rule={k: rates({i: gold[i][k] for i in CASES}, {i: k in flags[i] for i in CASES}) for k in RULES},
            attention=sum(r[mode]["attention"] for r in predictions),
            context_only=sum(r[mode]["status"] == "needs_context" for r in predictions))
    return output


def execute(args):
    folder = args.folder
    key = assignments(folder)
    state, lock = collect(folder, key, args.command)
    if args.command in ("status", "disputes"):
        return state
    require(lock is not None, "Independent returns required")
    target = folder / "P8-locked.json"
    if args.command == "lock":
        require(args.confirm_independence, "Confirm expertise, independence and blinding outside the tool first")
        return dict(state="locked", lock_sha256=write(target, lock))
    require(args.lock_sha256 and args.predictions, "Supply independently retained digest and sealed predictions")
    original, pin = read(target, args.lock_sha256)
    require(original == lock and pin == digest(encode(lock)), "Original ballots changed")
    predictions, _ = read(args.predictions, PREDICTIONS)
    result = score(lock, predictions)
    result["lock_sha256"] = pin
    write(folder / "P8-human-score.json", result)
    return dict(state="scored", short=result["short"]["patch"], whole=result["whole"]["patch"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=["status", "disputes", "lock", "score"])
    cli.add_argument("--folder", type=Path, default=Path("."))
    cli.add_argument("--confirm-independence", action="store_true")
    cli.add_argument("--lock-sha256")
    cli.add_argument("--predictions", type=Path)
    try:
        print(json.dumps(execute(cli.parse_args()), indent=2))
        return 0
    except (ValueError, TypeError, OSError, KeyError, RecursionError) as exc:
        print("STOP. Preserve all originals.", str(exc) if type(exc) is ValueError else type(exc).__name__,
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
