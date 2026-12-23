"""Join three scanner runs only when case IDs and patch digests agree."""
import argparse
import csv
import sys
from pathlib import Path

from .evaluate import evaluate, public, read, synthetic


def index(rows):
    result = {r["id"]: r for r in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate case ID")
    return result


def observations(row):
    return " ".join(f"{rule}/{kind}" for rule, kind in row["signals"]) or row["actual"]


def compare(cache, previous, upstream):
    # The historical general comparison predates the separate survival suite.
    prior = index([r for suite in ("synthetic", "public") for r in previous[suite]["cases"]])
    general = index(upstream)
    control = general.pop("upstream-smoke")
    if "ASSERTION_WEAKENED" not in control["rules"]:
        raise ValueError("Missing general baseline control")
    current = index([*evaluate(synthetic()), *evaluate(public(cache))])
    if current.keys() != prior.keys() or current.keys() != general.keys():
        raise ValueError("Case set differs")
    for key, row in current.items():
        other = prior[key]
        if any(other[k] != row[k] for k in ("suite", "rule", "expected", "patch_sha256")):
            raise ValueError("Previous run does not match")
        if general[key]["patch_sha256"] != row["patch_sha256"]:
            raise ValueError("General run does not match")
        yield [row["suite"], key, row["patch_sha256"], row["rule"], row["expected"],
               " ".join(general[key]["rules"]) or "no_finding", observations(other),
               observations(row), int(row["exact"])]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("cache", "previous", "upstream"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["suite", "id", "patch_sha256", "rule", "expected", "general_v1.7.0",
                     "experimental_1", "experimental_2", "exact_2"])
    writer.writerows(compare(args.cache, read(args.previous), read(args.upstream)))
