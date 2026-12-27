"""Locked context-sensitivity study. Keep individual predictions private."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
from statistics import quantiles

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from .blind500 import (HERE, MODES, capture, checked_inputs, digest, encoded,
                       manifest as previous500, metrics, read)
from .regression500 import manual_comparison, strict_record
from .replay_git import git_replay

LOCK = "57759951e679696f375e7061ef0c2e0d2a0e97d782d4e2ab81d98867c2e23e2e"
SCANNER = "942d251f9169a7b78b6bced7ad2b92d9120daa3c2777bcdb5b1906137fa4effc"
POLICY = "1246cc3e89b063fdf8d9d2118f0eaaad8444b8e3253f524cbb6f982bb038ce91"


def freeze():
    package = HERE.parent / "biostat_audit"
    if digest(encoded({p.name: digest(p.read_bytes()) for p in package.glob("*.py")})) != SCANNER:
        raise ValueError("Scanner changed. Use the locked checkout for this replay.")


def validate(cases, previous):
    if len(previous) != 980 or [c["id"] for c in cases] != [f"holdout7-{i:04d}" for i in range(1, 1001)]:
        raise ValueError("Wrong sample sizes or order")
    for field, n in (("repo", 100), ("sha", 1000), ("patch_sha256", 1000), ("body_sha256", 1000)):
        selected = {c[field].casefold() for c in cases}
        old = {c[field].casefold() for c in previous if field in c}
        if len(selected) != n or old.intersection(selected):
            raise ValueError("Duplicate or prior " + field)
    projects = [c["repo"] for c in cases[:600:6]]
    for offset, size, folder in ((0, 6, "R/"), (600, 4, "tests/")):
        sample = cases[offset:offset+100*size]
        if [c["repo"] for c in sample] != [p for p in projects for _ in range(size)]:
            raise ValueError("Wrong project strata")
        if any(not c["file"].startswith(folder) or not c["file"].lower().endswith(".r") for c in sample):
            raise ValueError("Incorrect path stratum")


def manifest():
    files = [HERE / "holdout7" / f"{i:02d}.json" for i in range(1, 11)]
    if digest(b"".join(p.read_bytes() for p in files)) != LOCK:
        raise ValueError("Manifest changed")
    cases = [c for p in files for c in read(p)]
    previous = [c for name in ("public", "pharmaverse", "external", "holdout2",
                               "holdout3", "holdout4", "holdout5")
                for c in read(HERE / (name + ".json"))] + previous500()
    validate(cases, previous)
    return cases


def checked(cache, cases):
    for case, sha, raw, full in checked_inputs(cache, cases):
        if digest(raw.split(b"\n", 2)[2].removesuffix(b"\n")) != case["body_sha256"]:
            raise ValueError("Patch body mismatch")
        for field, ext in (("before_blob", ".before"), ("after_blob", ".source")):
            data = (cache / (case["sha"] + ext)).read_bytes()
            obj = b"blob " + str(len(data)).encode() + b"\0" + data
            if hashlib.sha1(obj).hexdigest() != case[field]:
                raise ValueError("Git blob mismatch")
        yield case, sha, raw, full


def snapshot(report):
    result = capture(report)
    pending = [t for t in report["boundary_recovery"] if t.get("caller_verified") is False]
    if report["unverified_callers"] != len(pending):
        raise ValueError("Caller check mismatch")
    if pending:
        props = sarif(report)["runs"][0]["properties"]
        md = markdown(report)
        if props["unverified_callers"] != len(pending) or any(
                t not in props["boundary_recovery"] or t.get("qc_check", "") not in md for t in pending):
            raise ValueError("Missing QC metadata")
    result["pending"] = pending
    return result


def scan(cache, cases):
    freeze()
    for c, sha, raw, full in checked(cache, cases):
        image = (cache / (c["sha"] + ".source")).read_bytes()
        row = dict(id=c["id"], patch=c["patch_sha256"], expanded_sha256=digest(full))
        for name, data, settings in (
            ("original", raw, {}),
            ("assisted", raw, dict(after_image=image, after_sha256=sha)),
            ("expanded", full, dict(strict_context=True)),
        ):
            report = audit(data, preset="cdisc", **settings)
            if name == "original" and report["policy_sha256"] != POLICY:
                raise ValueError("Unexpected policy")
            row[name] = snapshot(report)
        yield row


def verify_git(cache, cases, rows):
    pairs = (tuple((cache / (c["sha"] + ext)).read_bytes() for ext in (".before", ".source"))
             for c in cases)
    for row, rebuilt in zip(rows, git_replay(pairs, exact_bytes=True), strict=True):
        if snapshot(rebuilt) != row["expanded"]:
            raise ValueError("Git mismatch for " + row["id"])


def evidence(x):
    return x["observations"], x["pending"]


def interval(cases, rows, mode, draws=5000):
    groups = {}
    for c, row in zip(cases, rows, strict=True):
        a, b = row[mode], row["expanded"]
        same = a["observations"] == b["observations"]
        group = groups.setdefault(c["repo"], [0]*7)
        for i, val in enumerate((a["parsed_hunks"], a["hunks"], same, 1, evidence(a) == evidence(b),
                                 bool(a["observations"] or b["observations"]) and same,
                                 bool(a["observations"] or b["observations"]))):
            group[i] += val
    rng = random.Random(1000)
    samples = list(groups.values())
    keys = {"coverage": (0, 1), "full": (2, 3), "with_checks": (4, 3), "active": (5, 6)}
    values = {k: [] for k in keys}
    for _ in range(draws):
        totals = list(map(sum, zip(*rng.choices(samples, k=len(samples)))))
        for k, (n, d) in keys.items():
            if totals[d]:
                values[k].append(totals[n]/totals[d])
    result = {}
    for k, sample in values.items():
        bounds = None
        if len(sample) > 1:
            q = quantiles(sample, n=40, method="inclusive")
            bounds = [q[0], q[-1]]
        result[k] = dict(valid=len(sample), draws=draws, percentile95=bounds)
    return result


def details(rows):
    result = {m: metrics(rows, m) for m in MODES}
    pending = {m: [r[m]["pending"] for r in rows] for m in MODES}
    for m in ("original", "assisted"):
        pairs = [(r[m], r["expanded"]) for r in rows]
        result[m]["incomplete_mismatches"] = sum(
            a["parsed_hunks"] < a["hunks"] and a["observations"] != b["observations"]
            for a, b in pairs)
        result[m]["quiet_with_tasks"] = sum(not a["observations"] and bool(a["pending"]) for a, _ in pairs)
        result[m]["review_active"] = sum(a["status"] == "review" or b["status"] == "review" for a,b in pairs)
        result[m]["status_table"] = dict(Counter(a["status"]+"/"+b["status"] for a,b in pairs))
    result["manual"] = manual_comparison(rows, pending)
    result["assisted_changes"] = sum(r["original"]["observations"] != r["assisted"]["observations"] for r in rows)
    return result


def aggregate(cases, rows):
    if len(rows) != 1000 or [row["patch"] for row in rows] != [c["patch_sha256"] for c in cases]:
        raise ValueError("Incomplete or reordered predictions")
    return dict(manifest_sha256=LOCK, scanner_sha256=SCANNER, policy_sha256=POLICY,
                first_sha256=digest(encoded(rows)), strict_sha256=strict_record(rows),
                all=details(rows), R=details(rows[:600]), tests=details(rows[600:]),
                intervals={m: interval(cases, rows, m) for m in ("original", "assisted")})


def public_record(result):
    return dict(aggregate_sha256=digest(encoded(result)),
                **{k: v for k, v in result.items() if k not in ("R", "tests")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--git", action="store_true")
    args = parser.parse_args()
    cases = manifest()
    rows = list(scan(args.cache, cases))
    if args.private:
        with args.private.open("xb") as stream:
            stream.write(encoded(rows))
    result = aggregate(cases, rows)
    if args.check and public_record(result) != read(HERE / "holdout7-summary.json"):
        raise ValueError("First run changed")
    if args.git:
        verify_git(args.cache, cases, rows)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
