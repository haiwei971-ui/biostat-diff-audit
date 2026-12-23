"""Pair the pre-survival scanner's JSON and current outputs on the frozen survival inputs."""
import argparse
import csv
import sys
from pathlib import Path

from .compare import index, observations
from .evaluate import evaluate, read, survival


def compare(previous):
    prior = index(previous["survival"]["cases"])
    current = index(list(evaluate(survival())))
    if prior.keys() != current.keys():
        raise ValueError("Case set differs")
    for key, row in current.items():
        old = prior[key]
        if any(old[k] != row[k] for k in ("suite", "rule", "expected", "patch_sha256")):
            raise ValueError("Baseline input or label differs")
        yield [key, row["rule"], row["patch_sha256"], row["expected"],
               observations(old), observations(row), int(row["exact"])]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "rule", "patch_sha256", "expected", "experimental_2", "experimental_3", "exact"])
    writer.writerows(compare(read(parser.parse_args().previous)))
