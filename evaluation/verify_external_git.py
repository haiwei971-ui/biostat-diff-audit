"""Cross-check the 50 frozen references by replaying actual blobs through Git."""
import argparse
from pathlib import Path

from .evaluate import HERE, read
from .external import decision, external_inputs, groups
from .replay_git import git_replay


def verify(cache):
    # external_inputs checks both blob digests and the GitHub patch. Rebuild
    # the Git pairs from the two blobs independently of patch expansion.
    def pairs():
        for case, _, _, _ in external_inputs(cache):
            def text(ext):
                return (cache / (case["sha"] + ext)).read_bytes().decode().replace("\r\n", "\n").removesuffix("\n")
            yield text(".before"), text(".source")

    rows = groups(read(HERE / "external-results.json"))["external"]
    for row, report in zip(rows, git_replay(pairs()), strict=True):
        if decision(report) != row["expanded"]:
            raise ValueError("Reference mismatch for " + row["id"])
    print(f"{len(rows)} strict reports reproduced from normalized Git pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    verify(parser.parse_args().cache)
