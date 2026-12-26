"""Cross-check the 50 frozen references by replaying actual blobs through Git."""
import argparse
from pathlib import Path

from .external import decision, external_inputs, reference
from .replay_git import git_replay


def verify(cache, holdout2=False):
    # external_inputs checks both blob digests and the GitHub patch. Rebuild
    # the Git pairs from the two blobs independently of patch expansion.
    def pairs():
        for case, _, _, _ in external_inputs(cache, holdout2):
            def text(ext):
                return (cache / (case["sha"] + ext)).read_bytes().decode().replace("\r\n", "\n").removesuffix("\n")
            yield text(".before"), text(".source")

    rows = reference(holdout2)
    for row, report in zip(rows, git_replay(pairs()), strict=True):
        if decision(report) != row["expanded"]:
            raise ValueError("Reference mismatch for " + row["id"])
    print(f"{len(rows)} strict reports reproduced from normalized Git pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--holdout2", action="store_true")
    args = parser.parse_args()
    verify(args.cache, args.holdout2)
