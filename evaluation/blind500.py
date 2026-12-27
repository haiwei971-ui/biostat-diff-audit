"""Offline first score and aggregate-only checks for the sixth holdout."""
import argparse
from collections import Counter
import json
from pathlib import Path

from biostat_audit import audit
from .external import HERE, checked_inputs, decision, digest, read, summarize
from .replay_git import git_replay

LOCK = "5c7e3a4bf913979a195c4b1a7c987fdfead8efa6e275c55c525e1d0738defeec"
POLICY = "1f9da141246b7fc82235eb6b6fefde00c35f59423718371203686c302c230745"
MODES = ("original", "assisted", "expanded")


def manifest():
    files = [HERE / "holdout6" / f"{j:02d}.json" for j in range(1, 6)]
    if digest(b"".join(p.read_bytes() for p in files)) != LOCK:
        raise ValueError("Manifest drift")
    cases = [c for p in files for c in read(p)]
    previous = [c for n in ("public", "pharmaverse", "external", "holdout2",
                             "holdout3", "holdout4", "holdout5")
                for c in read(HERE / (n + ".json"))]
    if [c["id"] for c in cases] != [f"holdout6-{i:03d}" for i in range(1, 501)]:
        raise ValueError("Unexpected case order")
    for key, size in (("repo", 50), ("sha", 500), ("patch_sha256", 500)):
        values = {c[key].casefold() for c in cases}
        if len(values) != size or values.intersection(c[key].casefold() for c in previous):
            raise ValueError("Overlap or duplicate " + key)
    for start, stop, count, folder in ((0, 300, 6, "R/"), (300, 500, 4, "tests/")):
        group = cases[start:stop]
        if (set(Counter(c["repo"] for c in group).values()) != {count}
                or not all(c["file"].startswith(folder) for c in group)):
            raise ValueError("Unexpected sampling stratum")
    return cases


def capture(report):
    return dict(**decision(report), observations=report["observations"],
                policy=report["policy_sha256"],
                caller_checks=sum(r.get("caller_verified") is False
                                  for r in report["boundary_recovery"]))


def scan(cache):
    for case, expected, raw, full in checked_inputs(cache, manifest()):
        image = (cache / (case["sha"] + ".source")).read_bytes()
        original = audit(raw, preset="cdisc")
        if original["policy_sha256"] != POLICY:
            raise ValueError("Original policy changed")
        assisted = audit(raw, preset="cdisc", after_image=image, after_sha256=expected)
        expanded = audit(full, preset="cdisc", strict_context=True)
        yield dict(id=case["id"], patch=case["patch_sha256"], expanded_sha256=digest(full),
                   original=capture(original), assisted=capture(assisted), expanded=capture(expanded))


def items(report):
    return Counter((o["rule"], o.get("old_line"), o.get("new_line"))
                   for o in report["observations"] if o["status"] == "review")


def metrics(rows, mode):
    result = summarize(rows, mode)
    result["matches"] = {k: len(rows) - len(v) for k, v in result.pop("differences").items()}
    pairs = [(r[mode], r["expanded"]) for r in rows]
    active = [(a, b) for a, b in pairs if a["observations"] or b["observations"]]
    result.update(
        full_matches=sum(a["observations"] == b["observations"] for a, b in pairs),
        active=len(active),
        active_matches=sum(a["observations"] == b["observations"] for a, b in active),
        matched_items=sum((items(a) & items(b)).total() for a, b in pairs),
        patch_only_items=sum((items(a) - items(b)).total() for a, b in pairs),
        strict_only_items=sum((items(b) - items(a)).total() for a, b in pairs),
        review_files=sum(a["status"] == "review" for a, _ in pairs),
        context_only_files=sum(a["status"] == "needs_context" for a, _ in pairs),
        caller_checks=sum(a["caller_checks"] for a, _ in pairs),
        caller_files=sum(a["caller_checks"] > 0 for a, _ in pairs),
        strict_review_unflagged=sum(a["status"] != "review" and b["status"] == "review"
                                    for a, b in pairs),
        flagged_strict_unflagged=sum(a["status"] == "review" and b["status"] != "review"
                                     for a, b in pairs))
    return result


def encoded(rows):
    return (json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n").encode()


def aggregate(rows):
    groups = {"all": rows, "R": rows[:300], "tests": rows[300:]}
    return dict(manifest_sha256=LOCK, first_sha256=digest(encoded(rows)),
                groups={name: {m: metrics(rs, m) for m in MODES} for name, rs in groups.items()})


def public_record(result):
    """Withhold stratified results during review, but bind the entire original report."""
    return dict(manifest_sha256=result["manifest_sha256"], first_sha256=result["first_sha256"],
                aggregate_sha256=digest(encoded(result)), all=result["groups"]["all"])


def verify_git(cache, rows):
    def endpoints():
        for c in manifest():
            yield tuple((cache / (c["sha"] + ext)).read_bytes() for ext in (".before", ".source"))
    for row, report in zip(rows, git_replay(endpoints(), exact_bytes=True), strict=True):
        if capture(report) != row["expanded"]:
            raise ValueError("Git replay discrepancy for " + row["id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--private", type=Path, help="Write a new private predictions file")
    parser.add_argument("--check", action="store_true", help="Compare to pinned aggregates and first hash")
    parser.add_argument("--git", action="store_true", help="Independently rebuild Git pairs")
    args = parser.parse_args()
    rows = list(scan(args.cache))
    if args.private:
        with args.private.open("xb") as stream:
            stream.write(encoded(rows))
    result = aggregate(rows)
    if args.check and public_record(result) != read(HERE / "holdout6-summary.json"):
        raise ValueError("First score changed")
    if args.git:
        verify_git(args.cache, rows)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
