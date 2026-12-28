"""Exercise Git evidence creation and pinned replay on the existing development cohort."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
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
        counts["caller_checks_match"] += int(result["caller_checks_match"])
        counts["observations_and_callers_match"] += int(result["observations_and_callers_match"])
        after_replay = result.get("caller_replay", result)
        counts["caller_checks_match_after_replay"] += int(after_replay["caller_checks_match"])
        counts["observations_and_callers_match_after_replay"] += int(after_replay["observations_and_callers_match"])
        if primary["unverified_callers"]:
            folder = Path(target) / "primary"
            rows = json.loads((folder / "callers.json").read_bytes())
            original = json.loads((folder / "report.json").read_bytes())
            tasks = [t for t in original["boundary_recovery"] if t.get("caller_verified") is False]
            keys = ("file_index", "hunk_index", "method")
            restored = [r for r in rows if r["status"] == "restored"]
            unresolved = [r for r in rows if r["status"] == "open"]
            if (len(rows) != len(tasks) or len(rows) != after_replay["attempted"]
                    or any(r[k] != t[k] for r, t in zip(rows, tasks) for k in keys)
                    or len(restored) != after_replay["restored"] or len(unresolved) != after_replay["remaining"]
                    or result["passes"]["whole"]["unverified_callers"] != 0
                    or after_replay["caller_checks_match"] != (not unresolved)
                    or after_replay["observations_and_callers_match"] != (not unresolved and result["observations_match"])
                    or any(r["added_before"] + r["added_after"] <= 0 for r in restored)
                    or not result["attention_required"]):
                raise ValueError("Invalid caller evidence")
            counts["caller_tasks"] += len(tasks)
            counts["restored_callers"] += len(restored)
            counts["remaining_callers"] += len(unresolved)
            counts["restored_observations"] += sum(r["observations"] for r in restored)
            counts["whole_windows"] += sum(r["whole_window"] for r in restored)
            counts["local_windows"] += sum(not r["whole_window"] for r in restored)
            counts.update("restored_" + r["method"] for r in restored)
        for name, info in result["passes"].items():
            path = Path(target) / name / "gaps.json"
            gaps = json.loads(path.read_bytes()) if path.is_file() else []
            rows = Counter(row["direction"] for row in gaps)
            if (info["gap_directions"] != dict(rows) or len(gaps) != info["hunks"] - info["parsed_hunks"]
                    or len({g["hunk_index"] for g in gaps}) != len(gaps)
                    or any(not g["anchors"] for g in gaps)):
                raise ValueError("Incomplete coverage evidence")
            counts.update({f"{name}_gap_{key}": value for key, value in rows.items()})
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


def accept(stats):
    """Require new results and preserve the comparable pre-restoration baseline."""
    baseline = json.loads(Path(__file__).with_name("verify-evidence.json").read_bytes())
    expected = json.loads(Path(__file__).with_name("verify-caller-replay.json").read_bytes())
    if stats != expected:
        return False
    totals = stats["totals"]
    # "check_callers" was the number of pairs requiring caller work before
    # replay. A restored case keeps a separate semantic review action.
    for key, value in baseline["totals"].items():
        if key != "check_callers" and totals.get(key) != value:
            return False
    return (all(stats[k] == baseline[k] for k in ("git", "manifest_sha256", "pairs"))
            and baseline["totals"]["check_callers"] == stats["pairs"] - totals["caller_checks_match"]
            and totals["caller_tasks"] == totals["remaining_callers"] + totals["restored_callers"]
            and totals["restored_callers"] == totals["local_windows"] + totals["whole_windows"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--check", action="store_true", help="Require the recorded Git version and exact aggregate results")
    args = parser.parse_args(argv)
    stats = replay(args.cache)
    print(json.dumps(stats, indent=2, sort_keys=True))
    if stats["totals"]["stopped"] or stats["totals"].get("verified") != stats["pairs"]:
        return 1
    if args.check and not accept(stats):
        print("Replay differs from the recorded Git version, manifest or results. Inspect before updating.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
