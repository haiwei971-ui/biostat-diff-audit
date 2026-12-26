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


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest():
    path = HERE / "external.json"
    if digest(path.read_bytes()) != LOCK:
        raise ValueError("Held-out manifest changed")
    return read(path)


def external_inputs(cache):
    for case in manifest():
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pharmaverse_cache", type=Path)
    parser.add_argument("external_cache", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    prior = list(replay(args.pharmaverse_cache, file_inputs(args.pharmaverse_cache)))
    for observed, pinned in zip(prior, read(HERE / "pharmaverse-coverage.json"), strict=True):
        if observed["expanded_sha256"] != pinned["expanded"]["sha256"]:
            raise ValueError("Development input drift")
        for mode in ("original", "expanded"):
            if any(pinned[mode][k] != v for k, v in observed[mode].items()):
                raise ValueError("Development report drift")
    rows = prior + list(replay(args.external_cache, external_inputs(args.external_cache)))
    splits = groups(rows)
    if args.check:
        if rows != read(HERE / "external-results.json"):
            raise SystemExit("External results differ from the saved run")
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
