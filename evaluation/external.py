"""Compare original, optional verified-prefix and strict whole-file inputs offline."""
import argparse
import hashlib
import json
from pathlib import Path

from biostat_audit import audit
from biostat_audit.patch import parse
from .coverage import expand
from .evaluate import HERE, read
from .pharmaverse import agreement, file_inputs

LOCK = "e324f86c91996e4e7d4c7775d59cfc582b77b423fce0a62cab22f5932b302d8c"
SECOND_LOCK = "5a46754f9e6ad4b112eadb5ae14fa665cea07aa2000c936391b5b4a73b28f409"
THIRD_LOCK = "8463a9d3e415734282d13860b992f5ebc7f4fbcc78f6ee645fcde54ac0f5b392"
FOURTH_LOCK = "9ed07466fbb4c29131910422241b087e92cd5ff9a8dc40877c3584441327d4af"
FIFTH_LOCK = "407670adcdaa9ab9780e09c748d437955459ea3f2b42e54a84ab249ad035c759"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(holdout2=False, *, holdout3=False, holdout4=False, holdout5=False):
    if sum((holdout2, holdout3, holdout4, holdout5)) > 1:
        raise ValueError("Select only one held-out project set")
    path, expected = HERE / "external.json", LOCK
    if holdout2:
        path, expected = HERE / "holdout2.json", SECOND_LOCK
    if holdout3:
        path, expected = HERE / "holdout3.json", THIRD_LOCK
    if holdout4:
        path, expected = HERE / "holdout4.json", FOURTH_LOCK
    if holdout5:
        path, expected = HERE / "holdout5.json", FIFTH_LOCK
    if digest(path.read_bytes()) != expected:
        raise ValueError("Held-out manifest changed")
    return read(path)


def external_inputs(cache, holdout2=False, *, holdout3=False, holdout4=False, holdout5=False):
    cases = manifest(holdout2, holdout3=holdout3, holdout4=holdout4, holdout5=holdout5)
    yield from checked_inputs(cache, cases)


def checked_inputs(cache, cases):
    """Validate a pre-locked selection before yielding its paired diff inputs."""
    for case in cases:
        sha = case["sha"]
        data = read(cache / (sha + ".json"))
        if data["sha"] != sha or [p["sha"] for p in data["parents"]] != [case["parent"]]:
            raise ValueError("Unexpected commit or parent for " + case["id"])
        file, = [f for f in data["files"] if f["filename"] == case["file"]]
        name = case["file"]
        header = f"--- a/{name}\n+++ b/{name}\n"
        body = file["patch"].replace("\r\n", "\n").rstrip("\n")
        original = (header + body + "\n").encode()
        before = (cache / (sha + ".before")).read_bytes()
        after = (cache / (sha + ".source")).read_bytes()
        for key, value in (("patch", original), ("before", before), ("after", after)):
            if digest(value) != case[key + "_sha256"]:
                raise ValueError(f"{case['id']} failed {key} digest check")
        text = after.decode().replace("\r\n", "\n")
        full = (header + expand(body, text) + "\n").encode()
        hunk, = parse(full)
        if (hunk.old != before.decode().replace("\r\n", "\n").removesuffix("\n")
                or hunk.new != text.removesuffix("\n")):
            raise ValueError("Endpoint mismatch for " + case["id"])
        yield case, case["after_sha256"], original, full


def decision(report):
    return dict(status=report["status"], needs_context=report["needs_context"],
                parsed_hunks=report["parsed_hunks"], hunks=report["hunks"],
                decisions=[{key: d[key] for key in ("rule", "status", "old_line", "new_line")}
                           for d in report["observations"]])


def replay(cache, inputs):
    for case, expected, raw, full in inputs:
        image = (cache / (case["sha"] + ".source")).read_bytes()
        # Keep the three scans independent. No reference result is passed to audit.
        original = audit(raw, preset="cdisc")
        assisted = audit(raw, preset="cdisc", after_image=image, after_sha256=expected)
        expanded = audit(full, preset="cdisc", strict_context=True)
        windows = [[r["hunk_index"], r["verified_prefix_lines"]] for r in assisted["boundary_recovery"]
                   if "verified_prefix_lines" in r]
        yield dict(id=case["id"], expanded_sha256=digest(full), original=decision(original),
                   assisted=decision(assisted), expanded=decision(expanded), windows=windows)


def summarize(rows, mode):
    pairs = [dict(id=row["id"], original=row[mode], expanded=row["expanded"]) for row in rows]
    reports = [r["original"] for r in pairs]
    return dict(files=len(rows), complete=sum(r["hunks"] == r["parsed_hunks"] > 0 for r in reports),
                parsed=sum(r["parsed_hunks"] for r in reports), hunks=sum(r["hunks"] for r in reports),
                context=sum(r["needs_context"] for r in reports),
                review=sum(d["status"] == "review" for r in reports for d in r["decisions"]),
                differences=agreement(pairs))


def groups(rows):
    prior, held = rows[:20], rows[20:]
    if ([r["id"] for r in prior] != [c["id"] for c in read(HERE / "pharmaverse.json")]
            or [r["id"] for r in held] != [c["id"] for c in manifest()]):
        raise ValueError("Unexpected split or sample order")
    return {"development": prior, "added": held[:30], "combined": rows[:50], "external": held}


def reference(holdout2=False, *, holdout3=False, holdout4=False, holdout5=False):
    name = "external-regression.json"
    if holdout2:
        name = "holdout2-regression.json"
    if holdout3:
        name = "holdout3-regression.json"
    if holdout4:
        name = "holdout4-paired8.json"
    if holdout5:
        name = "holdout5-regression.json"
    rows = read(HERE / name)
    if [r["id"] for r in rows] != [case["id"] for case in manifest(holdout2, holdout3=holdout3, holdout4=holdout4, holdout5=holdout5)]:
        raise ValueError("Unexpected sample order")
    return rows


def sample_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--holdout2", action="store_true", help="Regression on the second 50")
    group.add_argument("--holdout3", action="store_true", help="Regression on the third 50")
    group.add_argument("--holdout4", action="store_true", help="Regression on the fourth 100")
    group.add_argument("--holdout5", action="store_true", help="Regression on the fifth 200")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Pharmaverse cache, or the selected holdout cache")
    parser.add_argument("external_cache", type=Path, nargs="?")
    sample_options(parser)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.holdout2 or args.holdout3 or args.holdout4 or args.holdout5:
        if args.external_cache:
            parser.error("Supply only the selected holdout cache")
        sample = dict(holdout2=args.holdout2, holdout3=args.holdout3, holdout4=args.holdout4, holdout5=args.holdout5)
        rows = list(replay(args.cache, external_inputs(args.cache, **sample)))
        splits = {next(k for k, selected in sample.items() if selected): rows}
        expected = reference(**sample) if args.check else None
    else:
        if not args.external_cache:
            parser.error("Supply both the Pharmaverse and first external caches")
        prior = list(replay(args.cache, file_inputs(args.cache)))
        for observed, pinned in zip(prior, read(HERE / "pharmaverse-coverage.json"), strict=True):
            if observed["expanded_sha256"] != pinned["expanded"]["sha256"]:
                raise ValueError("Development input drift")
            for mode in ("original", "expanded"):
                if any(pinned[mode][k] != v for k, v in observed[mode].items()):
                    raise ValueError("Development report drift")
        rows = prior + list(replay(args.external_cache, external_inputs(args.external_cache)))
        splits = groups(rows)
        expected = read(HERE / "external-results.json")[:20] + reference() if args.check else None
    if args.check:
        if rows != expected:
            raise SystemExit("Results differ from the saved run")
        for label, sample in splits.items():
            for mode in ("original", "assisted", "expanded"):
                rep = summarize(sample, mode)
                n = rep["files"]
                print(f"{label} {mode}  {rep['complete']}/{n} complete, "
                      f"{rep['parsed']}/{rep['hunks']} hunks, {rep['context']} requesting context, "
                      f"{rep['review']} review observations")
                if mode != "expanded":
                    for key, diffs in rep["differences"].items():
                        print(f"  {key}  {n-len(diffs)}/{n}")
    else:
        # One line per case for stable diffs and a compact public record.
        print("[\n" + ",\n".join("  " + json.dumps(r, separators=(",", ":")) for r in rows) + "\n]")


if __name__ == "__main__":
    main()
