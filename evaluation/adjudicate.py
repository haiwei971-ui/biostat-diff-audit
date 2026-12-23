"""Offline replay for a separate review round using digest-named patches and two label files."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from biostat_audit.audit import RULES
from biostat_audit.patch import LIMIT
from .evaluate import evaluate, read, summarize


def decisions(data):
    by_digest = {}
    if not isinstance(data["reviewer"], str) or not data["reviewer"].strip():
        raise ValueError("Supply a distinct reviewer code")
    for row in data["decisions"]:
        key, rule, label = row["sha256"], row["rule"], row["label"]
        if not re.fullmatch("[a-f0-9]{64}", key) or key in by_digest:
            raise ValueError("Invalid or duplicate patch digest")
        if rule not in RULES or label not in ("review", "no_signal", "needs_context"):
            raise ValueError("Unknown target or label")
        if type(row["seconds"]) is not int or row["seconds"] < 0:
            raise ValueError("Supply whole seconds")
        by_digest[key] = (rule, label)
    return by_digest


def adjudicate(folder, first, second, third=None):
    reviews = [first, second] + ([third] if third is not None else [])
    a, b = decisions(first), decisions(second)
    if not a or a.keys() != b.keys():
        raise ValueError("Both reviewers must label the same nonempty set")
    if len({r["reviewer"].strip().casefold() for r in reviews}) != len(reviews):
        raise ValueError("Reviewer codes must be distinct")
    disputed = {k for k in a if a[k] != b[k]}
    final = decisions(third) if third is not None else {}
    if disputed != final.keys():
        raise ValueError("Provide a third decision for exactly the disputed patches")
    inputs = []
    for key in sorted(a):
        path = folder / (key + ".diff")
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected local patch files")
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT or hashlib.sha256(raw).hexdigest() != key:
            raise ValueError("Patch digest or size mismatch")
        rule, status = final.get(key, a[key])
        inputs.append(("adjudicated", key, rule, status, raw))
    rows = list(evaluate(inputs))
    return dict(initial_agreements=len(a)-len(disputed), disagreements=len(disputed),
                seconds_by_round=[sum(d["seconds"] for d in r["decisions"]) for r in reviews],
                metrics=summarize(rows), cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--third", type=Path)
    args = parser.parse_args()
    print(json.dumps(adjudicate(args.folder, read(args.first), read(args.second),
                               read(args.third) if args.third else None), indent=2))
