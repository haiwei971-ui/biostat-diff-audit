"""Replay all 500 cases against the frozen strict predictions, without publishing ballots."""
import argparse
import json
from pathlib import Path

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from .blind500 import (HERE, LOCK, capture, checked_inputs, digest, encoded, manifest,
                       metrics, read, verify_git)

# SHA-256 over ordered [ID, original digest, expanded digest, strict prediction]
# rows taken from the sealed first predictions, including all observation fields.
STRICT = "def197c3ebb79f6b2235e127d3ce8d0584d77bcd4239c34231f75f774a8359e1"
POLICY = "1246cc3e89b063fdf8d9d2118f0eaaad8444b8e3253f524cbb6f982bb038ce91"


def strict_record(rows):
    return digest(encoded([[r["id"], r["patch"], r["expanded_sha256"], r["expanded"]] for r in rows]))


def verify_first(path):
    data = path.read_bytes()
    if digest(data) != read(HERE / "holdout6-summary.json")["first_sha256"]:
        raise ValueError("Wrong first predictions")
    rows = json.loads(data)
    if strict_record(rows) != STRICT:
        raise ValueError("Strict reference mismatch")
    return rows


def transitions(first, current, mode):
    """Compare the same cases even if the number with observations changes."""
    kept = gained = lost = fixed_active = fixed_matches = 0
    for a, b in zip(first, current, strict=True):
        if a["id"] != b["id"] or a["expanded"] != b["expanded"]:
            raise ValueError("Mismatched reference or order")
        reference = a["expanded"]["observations"]
        old = a[mode]["observations"] == reference
        new = b[mode]["observations"] == reference
        kept += old and new
        gained += not old and new
        lost += old and not new
        if a[mode]["observations"] or reference:
            fixed_active += 1
            fixed_matches += new
    return dict(kept=kept, gained=gained, lost=lost, first_active=fixed_active,
                matched_on_first_active=fixed_matches)


def scan(cache, checks=None):
    for case, expected, raw, full in checked_inputs(cache, manifest()):
        image = (cache / (case["sha"] + ".source")).read_bytes()
        row = dict(id=case["id"], patch=case["patch_sha256"], expanded_sha256=digest(full))
        for name, data, options in [
            ("original", raw, {}),
            ("assisted", raw, dict(after_image=image, after_sha256=expected)),
            ("expanded", full, dict(strict_context=True)),
        ]:
            report = audit(data, preset="cdisc", **options)
            if name == "original" and report["policy_sha256"] != POLICY:
                raise ValueError("Regression policy changed")
            row[name] = capture(report)
            pending = [t for t in report["boundary_recovery"] if t.get("caller_verified") is False]
            if report["unverified_callers"] != len(pending):
                raise ValueError("Missing caller checks")
            if checks is not None:
                checks[name].append(pending)
            for item in report["boundary_recovery"]:
                if "qc_check" in item:
                    properties = sarif(report)["runs"][0]["properties"]
                    if (properties["unverified_callers"] != len(pending)
                            or item not in properties["boundary_recovery"]
                            or item["qc_check"] not in markdown(report)):
                        raise ValueError("Missing manual QC task")
        yield row


def aggregate(rows):
    if strict_record(rows) != STRICT:
        raise ValueError("The whole-file reference changed")
    def details(mode):
        results = metrics(rows, mode)
        misses = [r[mode] for r in rows if r[mode]["observations"] != r["expanded"]["observations"]]
        results["incomplete_mismatches"] = sum(a["parsed_hunks"] < a["hunks"] for a in misses)
        results["complete_mismatches"] = len(misses) - results["incomplete_mismatches"]
        return results
    return dict(manifest_sha256=LOCK, strict_sha256=STRICT, policy_sha256=POLICY,
                regression_sha256=digest(encoded(rows)),
                assisted_observation_changes=sum(r["original"]["observations"] !=
                                                 r["assisted"]["observations"] for r in rows),
                original=details("original"), assisted=details("assisted"))


def manual_comparison(rows, checks):
    """Also measure agreement when comparing outstanding caller work."""
    result = {"checks_sha256": digest(encoded(checks))}
    for mode in ("original", "assisted"):
        active = same = unresolved = scope_files = 0
        for row, source, reference in zip(rows, checks[mode], checks["expanded"], strict=True):
            a, b = row[mode], row["expanded"]
            if len(source) != a["caller_checks"] or len(reference) != b["caller_checks"]:
                raise ValueError("Caller count differs")
            if a["observations"] or b["observations"] or source or reference:
                active += 1
            same += a["observations"] == b["observations"] and source == reference
            count = sum(bool(item.get("unverified_scope")) for item in source)
            unresolved += count
            scope_files += count > 0
        result[mode] = dict(scope_tasks=unresolved, scope_files=scope_files,
                            observations_and_checks_equal=same,
                            active_with_checks=active, active_matches_with_checks=same-len(rows)+active)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--first", type=Path, help="Optionally verify the private first predictions")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--git", action="store_true")
    args = parser.parse_args()
    first = verify_first(args.first) if args.first else None
    checks = {mode: [] for mode in ("original", "assisted", "expanded")}
    rows = list(scan(args.cache, checks))
    result = aggregate(rows)
    result["manual"] = manual_comparison(rows, checks)
    if first is not None:
        result["paired"] = {m: transitions(first, rows, m) for m in ("original", "assisted")}
    if args.check:
        expected = read(HERE / "holdout6-recovery.json")
        if first is None:
            expected.pop("paired")
        if result != expected:
            raise ValueError("Regression results changed")
    if args.git:
        verify_git(args.cache, rows)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
