"""Run the versioned R context comparison. Never export individual predictions."""
import argparse
import json
from collections import Counter
from pathlib import Path

from biostat_audit import audit
from . import blind500, blind1000
from .blind500 import HERE, MODES, digest, encoded, items, read
from .regression500 import strict_record
from .regression1000 import paired

POLICY = "3f2584c3b00cf81fad83eea34fbafa44c4aed99bafa15012b34f875133edb76c"
STRICT = "87f47ee87ae7ac83848eac9ca9b7154c70c69e2415c0fee914d4b7050d41dcab"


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
            if name in ("original", "expanded") and report["policy_sha256"] != (
                    POLICY if name == "original" else STRICT):
                raise ValueError("Use the paired-13 checkout")
            row[name] = blind1000.snapshot(report)
        yield row


def task_locations(report):
    return Counter((t["file_index"], t["hunk_index"], t.get("old_line"), t.get("new_line"))
                   for t in report["pending"])


def compare(previous, rows):
    """Keep both the frozen reference and the new strict output visible."""
    lock = read(HERE / "holdout7-regression.json")
    if (digest(encoded(previous)) != lock["regression_sha256"] or
            strict_record(previous) != lock["strict_sha256"]):
        raise ValueError("Unexpected paired-12 replay")
    frozen = []
    changed = retained = added = lost = 0
    for prior, row in zip(previous, rows, strict=True):
        if any(prior[k] != row[k] for k in ("id", "patch", "expanded_sha256")):
            raise ValueError("Patch, order or expanded input changed")
        frozen.append(dict(row, expanded=prior["expanded"]))
        a, b = prior["expanded"], row["expanded"]
        changed += a["observations"] != b["observations"]
        retained += (items(a) & items(b)).total()
        added += (items(b) - items(a)).total()
        lost += (items(a) - items(b)).total()
    result = dict(prior_sha256=lock["regression_sha256"], changed_strict_lists=changed,
                  retained_strict_items=retained, added_strict_items=added, lost_strict_items=lost)
    for mode in MODES[:2]:
        metrics = paired(previous, frozen, mode)
        metrics["vs_prior_strict"] = blind500.metrics(frozen, mode)
        metrics["newly_equal"] = metrics["newly_different"] = 0
        for a, b in zip(previous, rows, strict=True):
            was = a[mode]["observations"] == a["expanded"]["observations"]
            now = b[mode]["observations"] == b["expanded"]["observations"]
            metrics["newly_equal"] += now and not was
            metrics["newly_different"] += was and not now
            if task_locations(a[mode]) - task_locations(b[mode]):
                raise ValueError("A prior manual task disappeared or moved")
        result[mode] = metrics
    return result


def summary(cases, rows, baseline=None):
    if (len(rows) != 1000 or [(r["id"], r["patch"]) for r in rows] !=
            [(c["id"], c["patch_sha256"]) for c in cases]):
        raise ValueError("Manifest mismatch")
    result = dict(manifest_sha256=blind1000.LOCK, policy_sha256=POLICY,
                  strict_policy_sha256=STRICT, strict_sha256=strict_record(rows),
                  regression_sha256=digest(encoded(rows)), all=blind1000.details(rows),
                  intervals={m: blind1000.interval(cases, rows, m) for m in MODES[:2]})
    if baseline is not None:
        result["comparison"] = compare(baseline, rows)
    return result


def previous_500(cache):
    rows = list(scan(cache, blind500.manifest(), previous=True))
    for mode in MODES[:2]:
        counts = blind500.metrics(rows, mode)
        if (counts["full_matches"], counts["parsed"], counts["matched_items"],
                counts["patch_only_items"], counts["strict_only_items"]) != (500, 1046, 45, 0, 0):
            raise ValueError("Previous 500 comparison changed")
    return dict(regression_sha256=digest(encoded(rows)), strict_sha256=strict_record(rows),
                all=blind1000.details(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--baseline", type=Path, help="Private paired-12 replay of these same patches")
    parser.add_argument("--previous", type=Path, help="Verify the separate 500-case cache")
    parser.add_argument("--git", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    cases = blind1000.manifest()
    rows = list(scan(args.cache, cases))
    result = summary(cases, rows, read(args.baseline) if args.baseline else None)
    if args.git:
        blind1000.verify_git(args.cache, cases, rows)
    if args.previous:
        result["previous_500"] = previous_500(args.previous)
    if args.check:
        record = read(HERE / "holdout7-paired13.json")
        if not args.baseline:
            record.pop("comparison")
        if not args.previous:
            record.pop("previous_500")
        if result != record:
            raise ValueError("Unexpected paired-13 results")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
