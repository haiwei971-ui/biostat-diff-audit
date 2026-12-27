"""Re-evaluate a development scanner against locked whole-file observations."""
import argparse
from collections import Counter
import json
from pathlib import Path

from biostat_audit import audit
from . import blind500, blind1000
from .blind500 import HERE, MODES, digest, encoded, items, read
from .regression500 import strict_record, transitions

POLICY = "0f52f51231ace0849e36e2ac8ec9b9ed8d690719d8502ce4bac8c52eda8884c2"
REFERENCE = "73cc15919de52a8a2d2862f808d904ce67464e9a55ce61fca1b5c2a1d80b3895"


def scan(cache, cases, previous=False):
    inputs = (blind500.checked_inputs if previous else blind1000.checked)(cache, cases)
    for case, expected, patch, full in inputs:
        image = (cache / (case["sha"] + ".source")).read_bytes()
        row = dict(id=case["id"], patch=case["patch_sha256"], expanded_sha256=digest(full))
        for name, data, options in (
            ("original", patch, {}),
            ("assisted", patch, dict(after_image=image, after_sha256=expected)),
            ("expanded", full, dict(strict_context=True)),
        ):
            report = audit(data, preset="cdisc", **options)
            if name == "original" and report["policy_sha256"] != POLICY:
                raise ValueError("Use the paired-12 checkout")
            row[name] = blind1000.snapshot(report)
        yield row


def scope_locations(a):
    return Counter((o["old_line"], o["new_line"]) for o in a["observations"] if o["rule"] == "scope")


def paired(first, rows, mode):
    """Attribute changes without treating whole-file predictions as true labels."""
    result = transitions(first, rows, mode)
    restored = lost = added = withdrawn = previous_scope = retained = transferred = 0
    for old, new in zip(first, rows, strict=True):
        a, b, ref = old[mode], new[mode], new["expanded"]
        initial, current, target = items(a), items(b), items(ref)
        restored += ((current & target) - (initial & target)).total()
        lost += ((initial & target) - (current & target)).total()
        added += ((current - target) - (initial - target)).total()
        withdrawn += ((initial - target) - (current - target)).total()
        start, end = scope_locations(a), scope_locations(b)
        tasks = Counter((p.get("old_line"), p.get("new_line")) for p in b["pending"]
                        if p.get("unverified_scope") and p.get("qc_check"))
        previous_scope += start.total()
        retained += (start & end).total()
        transferred += ((start - end) & tasks).total()
    if previous_scope != retained + transferred:
        raise ValueError("A previous scope request lost its location")
    return dict(**result, restored_items=restored, lost_items=lost,
                new_patch_only=added, withdrawn_patch_only=withdrawn,
                prior_scope=previous_scope, retained_scope=retained, transferred_scope=transferred)


def summary(cases, rows, first=None):
    if len(rows) != 1000 or strict_record(rows) != REFERENCE:
        raise ValueError("Whole-file predictions changed")
    result = dict(manifest_sha256=blind1000.LOCK, strict_sha256=REFERENCE, policy_sha256=POLICY,
                  regression_sha256=digest(encoded(rows)), all=blind1000.details(rows),
                  intervals={m: blind1000.interval(cases, rows, m) for m in MODES[:2]})
    for mode in MODES[:2]:
        result["all"][mode]["unparsed_also_incomplete_strict"] = sum(
            r[mode]["hunks"] - r[mode]["parsed_hunks"] for r in rows
            if r["expanded"]["parsed_hunks"] < r["expanded"]["hunks"])
    if first is not None:
        if digest(encoded(first)) != read(HERE / "holdout7-summary.json")["first_sha256"]:
            raise ValueError("Unexpected first predictions")
        result["paired"] = {mode: paired(first, rows, mode) for mode in MODES[:2]}
    return result


def check_previous(cache):
    rows = list(scan(cache, blind500.manifest(), previous=True))
    expected = read(HERE / "holdout6-recovery.json")
    for row in rows:
        row["expanded"].pop("pending")
    if strict_record(rows) != expected["strict_sha256"]:
        raise ValueError("Previous whole-file reference changed")
    for m in MODES[:2]:
        counts = blind500.metrics(rows, m)
        if any(counts[k] != expected[m][k] for k in counts):
            raise ValueError("Previous 500-patch comparison changed")
        if any(r[m]["observations"] != r["expanded"]["observations"] for r in rows):
            raise ValueError("Previous observation lists differ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--first", type=Path, help="Private first run for optional paired comparisons")
    parser.add_argument("--previous", type=Path, help="Also check the sixth holdout cache")
    parser.add_argument("--git", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    cases = blind1000.manifest()
    rows = list(scan(args.cache, cases))
    result = summary(cases, rows, read(args.first) if args.first else None)
    if args.git:
        blind1000.verify_git(args.cache, cases, rows)
    if args.previous:
        check_previous(args.previous)
    if args.check:
        record = read(HERE / "holdout7-regression.json")
        if not args.first:
            record.pop("paired")
        if result != record:
            raise ValueError("Unexpected regression results")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
