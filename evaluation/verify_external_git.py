"""Cross-check the frozen references by replaying actual blobs through Git."""
import argparse
from pathlib import Path

from .external import decision, external_inputs, reference, sample_options
from .replay_git import git_replay


def verify(cache, holdout2=False, *, holdout3=False, holdout4=False, holdout5=False):
    # external_inputs checks both blob digests and the GitHub patch. Rebuild
    # the Git pairs from the two blobs independently of patch expansion.
    def pairs():
        for case, _, _, _ in external_inputs(cache, holdout2, holdout3=holdout3, holdout4=holdout4, holdout5=holdout5):
            def text(ext):
                return (cache / (case["sha"] + ext)).read_bytes().decode().replace("\r\n", "\n").removesuffix("\n")
            yield text(".before"), text(".source")

    rows = reference(holdout2, holdout3=holdout3, holdout4=holdout4, holdout5=holdout5)
    for row, report in zip(rows, git_replay(pairs()), strict=True):
        if decision(report) != row["expanded"]:
            raise ValueError("Reference mismatch for " + row["id"])
    print(f"{len(rows)} strict reports reproduced from normalized Git pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    sample_options(parser)
    args = parser.parse_args()
    verify(args.cache, args.holdout2, holdout3=args.holdout3, holdout4=args.holdout4, holdout5=args.holdout5)
