"""Exercise Git evidence creation and pinned replay on the existing development cohort."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile

from biostat_audit.patch import parse
from biostat_audit.repository import diff_commits
from biostat_audit.verify import execute
from .blind1000 import LOCK, checked, manifest


def measure(repo, before, after, git):
    def snapshot(data):
        blob = git("hash-object", "-w", "--no-filters", "--stdin", data=data)
        tree = git("mktree", data=f"100644 blob {blob}\tsample.R\n".encode())
        return git("commit-tree", tree, "-m", "Temporary comparison endpoint")

    a, b = snapshot(before), snapshot(after)
    raw, _ = diff_commits(repo, a, b, whole_file=True)
    hunk, = parse(raw)
    normalized = tuple(x.decode().replace("\r\n", "\n").removesuffix("\n") for x in (before, after))
    if (hunk.old, hunk.new) != normalized or (hunk.old_start, hunk.new_start) != (1, 1):
        raise ValueError("Whole-file reconstruction failed")
    flags = ["--repo", str(repo), "--base", a, "--head", b, "--preset", "cdisc"]
    with tempfile.TemporaryDirectory() as work:
        target = str(Path(work) / "run")
        result, code = execute(flags + ["--out", target])
        if code == 2:
            return Counter(stopped=1, **{result["code"]: 1})
        if (result["operation"] != "created" or not result["evidence_verified"]
                or result["base_commit"] != a or result["head_commit"] != b
                or result["reviewer_decision"] is not None or code != int(result["attention_required"])):
            raise ValueError("Invalid run state")
        replay, second = execute(flags + ["--check", target, "--receipt-sha256", result["receipt_sha256"]])
        if second != code or replay != {**result, "operation": "verified"}:
            raise ValueError("Replay failed")
        primary = result["passes"]["primary"]
        counts = Counter(verified=1, attention=code, no_flags=1-code,
                         observations_match=int(result["observations_match"]),
                         primary_hunks=primary["hunks"], primary_parsed=primary["parsed_hunks"],
                         callers_only=int(primary["status"] == "no_signal" and primary["unverified_callers"] > 0))
        counts.update(result["next_actions"])
        return counts


def replay(cache):
    cases = manifest()
    totals = Counter(stopped=0)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Replay",
               GIT_COMMITTER_NAME="Replay", GIT_AUTHOR_EMAIL="replay@example.invalid",
               GIT_COMMITTER_EMAIL="replay@example.invalid")
    with tempfile.TemporaryDirectory() as repo:
        def git(*args, data=b""):
            return subprocess.run(["git", *args], input=data, cwd=repo, env=env,
                                  capture_output=True, check=True, timeout=30).stdout.strip().decode("ascii")

        git("init", "-q", "--template=")
        for case, _, _, _ in checked(cache, cases):
            before, after = ((cache / (case["sha"] + ext)).read_bytes() for ext in (".before", ".source"))
            totals.update(measure(repo, before, after, git))
        if totals["verified"] + totals["stopped"] != len(cases):
            raise ValueError("Unexpected denominator")
        return dict(git=git("--version"), manifest_sha256=LOCK, pairs=len(cases), totals=dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    stats = replay(parser.parse_args().cache)
    print(json.dumps(stats, indent=2, sort_keys=True))
    raise SystemExit(int(bool(stats["totals"]["stopped"])))
