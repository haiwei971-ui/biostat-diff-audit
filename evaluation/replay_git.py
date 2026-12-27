"""Verify --whole-file on reconstructed Git pairs from the pinned Pharmaverse inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from biostat_audit import audit
from biostat_audit.patch import parse
from biostat_audit.repository import diff_commits
from .evaluate import HERE, read
from .pharmaverse import file_inputs


def git_replay(pairs, *, exact_bytes=False):
    """Use an isolated object database. Never check out files or run the R source."""
    with tempfile.TemporaryDirectory() as root:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="Replay", GIT_COMMITTER_NAME="Replay",
                   GIT_AUTHOR_EMAIL="replay@example.invalid", GIT_COMMITTER_EMAIL="replay@example.invalid")

        def git(*args, data=b""):
            return subprocess.run(["git", *args], input=data, cwd=root, env=env,
                                  capture_output=True, check=True, timeout=30).stdout.strip().decode("ascii")

        git("init", "-q", "--template=")

        def snapshot(text):
            data = text if exact_bytes else (text + "\n").encode()
            blob = git("hash-object", "-w", "--no-filters", "--stdin", data=data)
            tree = git("mktree", data=f"100644 blob {blob}\tsample.R\n".encode())
            return git("commit-tree", tree, "-m", "Temporary comparison endpoint")

        for before, after in pairs:
            raw, _ = diff_commits(root, snapshot(before), snapshot(after), whole_file=True)
            # A missing final newline can be the only change. Normalize only
            # for the parsed text comparison, after Git has diffed the original blobs.
            if exact_bytes:
                before, after = (data.decode().replace("\r\n", "\n").removesuffix("\n")
                                 for data in (before, after))
            hunks = list(parse(raw))
            if (len(hunks) != 1 or hunks[0].old_start != 1 or hunks[0].new_start != 1
                    or (hunks[0].old, hunks[0].new) != (before, after)):
                raise ValueError("Git did not return complete endpoints")
            yield audit(raw, preset="cdisc", strict_context=True)


def verify(cache):
    pairs = []
    rows = read(HERE / "pharmaverse-coverage.json")
    if not rows:
        raise ValueError("Empty replay")
    for row, (case, digest, original, full) in zip(rows, file_inputs(cache), strict=True):
        if (case["id"] != row["id"] or case["sha"] != row["sha"] or digest != row["source_sha256"]
                or hashlib.sha256(original).hexdigest() != row["original"]["sha256"]
                or hashlib.sha256(full).hexdigest() != row["expanded"]["sha256"]):
            raise ValueError("Git replay inputs differ from pinned evidence")
        hunk, = parse(full)
        pairs.append((hunk.old, hunk.new))
    results = []
    for row, report in zip(rows, git_replay(pairs), strict=True):
        decisions = [{key: obs[key] for key in ("rule", "status", "old_line", "new_line")}
                     for obs in report["observations"]]
        results.append(dict(id=row["id"], parsed=report["parsed_hunks"] == report["hunks"] == 1,
                            same_decisions=decisions == row["expanded"]["decisions"],
                            status=report["status"], needs_context=report["needs_context"]))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    results = verify(parser.parse_args().cache)
    print(json.dumps(results, indent=2))
    if not all(r["parsed"] and r["same_decisions"] for r in results):
        raise SystemExit("Inspect differing Git pairs")
