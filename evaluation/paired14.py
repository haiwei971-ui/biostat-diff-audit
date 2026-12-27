"""Compare both policies, keeping incomplete coverage and caller tasks visible."""
import argparse
import json
from pathlib import Path

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from . import blind500, blind1000
from .blind500 import HERE, MODES, digest, encoded, items, read
from .regression500 import strict_record
from .regression1000 import paired
from .paired13 import task_locations

POLICY = "8d762f93a2b5f988e92212402571e926d6b00eb0f4247239cd7faa842a9e3983"
STRICT = "a7b082ca17c95b2ac79e3a6c78e77d3069c883fba4a9633861e296c6c5f34c5a"


def attention(report):
    return bool(report["observations"] or report["caller_checks"] or report["parsed_hunks"] < report["hunks"])


def checked_snapshot(report):
    data = blind1000.snapshot(report)
    expected = attention(data)
    props = sarif(report)["runs"][0]["properties"]
    tag = "Attention required · " + ("yes" if expected else "no")
    if (report["attention_required"] is not expected or props["attention_required"] is not expected
            or tag not in markdown(report)):
        raise ValueError("Inconsistent review flag")
    return data


def scan(cache, cases, previous=False):
    checked = blind500.checked_inputs if previous else blind1000.checked
    for case, expected, patch, full in checked(cache, cases):
        image = (cache / (case["sha"] + ".source")).read_bytes()
        row = dict(id=case["id"], patch=case["patch_sha256"], expanded_sha256=digest(full))
        for mode, source, settings in (
                ("original", patch, {}),
                ("assisted", patch, dict(after_image=image, after_sha256=expected)),
                ("expanded", full, dict(strict_context=True))):
            row[mode] = checked_snapshot(audit(source, preset="cdisc", **settings))
        if row["original"]["policy"] != POLICY or row["expanded"]["policy"] != STRICT:
            raise ValueError("Use the paired-14 checkout")
        yield row


def preserve(old, new):
    if any(old[k] != new[k] for k in ("id", "patch", "expanded_sha256")):
        raise ValueError("Input or ordering changed")
    for m in MODES:
        a, b = old[m], new[m]
        if items(a) != items(b):
            raise ValueError("Review locations changed")
        if task_locations(a) - task_locations(b):
            raise ValueError("Prior caller task missing")
        if attention(a) != attention(b):
            raise ValueError("Review workload changed")
        if (a["parsed_hunks"], a["hunks"]) != (b["parsed_hunks"], b["hunks"]):
            raise ValueError("Coverage accounting changed")


def compare(baseline, rows):
    lock = read(HERE / "holdout7-paired13.json")
    if (digest(encoded(baseline)) != lock["regression_sha256"]
            or strict_record(baseline) != lock["strict_sha256"]):
        raise ValueError("Unrecognized paired-13 results")
    frozen = []
    changed = 0
    for a, b in zip(baseline, rows, strict=True):
        preserve(a,b)
        changed += a["expanded"]["observations"] != b["expanded"]["observations"]
        frozen.append(dict(b, expanded=a["expanded"]))
    result = dict(baseline_sha256=lock["regression_sha256"], changed_strict_lists=changed)
    for m in MODES[:2]:
        result[m] = paired(baseline, frozen, m)
        result[m]["matches_prior_reference"] = blind500.metrics(frozen, m)["full_matches"]
        result[m]["attention_changed"] = sum(attention(a[m]) != attention(b[m])
                                             for a,b in zip(baseline, rows, strict=True))
    return result


def summary(cases, rows, previous=False):
    if len(rows) != (500 if previous else 1000) or any(
            (c["id"], c["patch_sha256"]) != (r["id"], r["patch"])
            for c,r in zip(cases, rows, strict=True)):
        raise ValueError("Incorrect manifest or order")
    result = dict(manifest_sha256=blind500.LOCK if previous else blind1000.LOCK,
                  policy_sha256=POLICY, strict_policy_sha256=STRICT,
                  regression_sha256=digest(encoded(rows)), strict_sha256=strict_record(rows),
                  all=blind1000.details(rows))
    for mode in MODES:
        result["all"][mode]["attention_files"] = sum(attention(r[mode]) for r in rows)
    if not previous:
        result["intervals"] = {m: blind1000.interval(cases, rows, m) for m in MODES[:2]}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--baseline", type=Path, help="Private paired-13 predictions, verified before use")
    parser.add_argument("--previous", type=Path, help="Separate 500-patch cache")
    parser.add_argument("--git", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    cases = blind1000.manifest()
    rows = list(scan(args.cache, cases))
    result = summary(cases, rows)
    if args.baseline:
        result["comparison"] = compare(read(args.baseline), rows)
    if args.previous:
        prev = blind500.manifest()
        result["previous_500"] = summary(prev, list(scan(args.previous, prev, True)), True)
    if args.git:
        blind1000.verify_git(args.cache, cases, rows)
    if args.check:
        record = read(HERE / "holdout7-paired14.json")
        if not args.baseline:
            record.pop("comparison")
        if not args.previous:
            record.pop("previous_500")
        if result != record:
            raise ValueError("Unexpected paired-14 result")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
