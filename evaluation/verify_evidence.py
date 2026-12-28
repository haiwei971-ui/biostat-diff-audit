"""Exercise Git evidence creation and pinned replay on the existing development cohort."""
import argparse
import hashlib
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from biostat_audit import audit
from biostat_audit.audit import RULESET
from biostat_audit.patch import parse
from biostat_audit.repository import diff_commits
from biostat_audit.verify import execute
from .blind1000 import LOCK, checked, manifest


# Current policy pins are independent of the archived paired-14 run.
POLICY = "3db0f9514cf3a24555412941591fde869c0f992ed28afdbdf53e929adcf17810"
STRICT = "73b6a64d184ab127369be71eef6132fa6df43447b909773403e2f3101d2f58b4"
RECORD = "verify-experimental-4.json"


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


def short_pair(case, raw, full, totals, observations):
    short = audit(raw, preset="cdisc")
    whole = audit(full, preset="cdisc", strict_context=True)
    if (short["policy_sha256"], whole["policy_sha256"]) != (POLICY, STRICT):
        raise ValueError("Unexpected replay policy")
    # Compare the original three-line patch separately from Git -W.
    # Bind order, positions, questions, identities and duplicate counts.
    if any(r["reviewer_decision"] is not None for r in (short, whole)):
        raise ValueError("Unexpected reviewer decision")
    observations.update(json.dumps([case["id"], short["observations"], whole["observations"]],
                                   sort_keys=True, separators=(",", ":")).encode() + b"\n")
    totals.update(short_hunks=short["hunks"], short_parsed=short["parsed_hunks"],
                  short_attention=int(short["attention_required"]), short_callers=short["unverified_callers"],
                  short_observations_match=int(short["observations"] == whole["observations"]),
                  whole_attention=int(whole["attention_required"]),
                  whole_review_rows=sum(o["status"] == "review" for o in whole["observations"]),
                  whole_context_rows=sum(o["status"] == "needs_context" for o in whole["observations"]))
    totals["short_pairs_with_callers"] += int(bool(short["unverified_callers"]))


def previous_cohort(cache):
    from .blind500 import LOCK as previous_lock, checked_inputs, manifest as previous_manifest
    cases = previous_manifest()
    totals = Counter()
    observations = hashlib.sha256()
    for case, _, raw, full in checked_inputs(cache, cases):
        short_pair(case, raw, full, totals, observations)
    return dict(manifest_sha256=previous_lock, pairs=len(cases), totals=dict(totals),
                ruleset=RULESET, policy_sha256=POLICY, strict_policy_sha256=STRICT,
                observations_sha256=observations.hexdigest())


def replay(cache):
    cases = manifest()
    totals = Counter(stopped=0)
    observations = hashlib.sha256()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Replay",
               GIT_COMMITTER_NAME="Replay", GIT_AUTHOR_EMAIL="replay@example.invalid",
               GIT_COMMITTER_EMAIL="replay@example.invalid")
    with tempfile.TemporaryDirectory() as repo:
        def git(*args, data=b""):
            return subprocess.run(["git", *args], input=data, cwd=repo, env=env,
                                  capture_output=True, check=True, timeout=30).stdout.strip().decode("ascii")

        git("init", "-q", "--template=")
        for case, _, raw, full in checked(cache, cases):
            short_pair(case, raw, full, totals, observations)
            before, after = ((cache / (case["sha"] + ext)).read_bytes() for ext in (".before", ".source"))
            totals.update(measure(repo, before, after, git))
        if totals["verified"] + totals["stopped"] != len(cases):
            raise ValueError("Unexpected denominator")
        return dict(git=git("--version"), manifest_sha256=LOCK, pairs=len(cases), totals=dict(totals),
                    ruleset=RULESET, policy_sha256=POLICY, strict_policy_sha256=STRICT,
                    observations_sha256=observations.hexdigest())


def accept(stats):
    """Pin the current rule generation and retain historical coverage and caller checks."""
    prior = json.loads(Path(__file__).with_name("verify-caller-replay.json").read_bytes())
    expected = json.loads(Path(__file__).with_name(RECORD).read_bytes())
    if stats != expected or any(stats[k] != prior[k] for k in ("git", "manifest_sha256", "pairs")):
        return False
    totals = stats["totals"]
    invariant = ("primary_hunks", "primary_parsed", "primary_gap_base_only", "primary_gap_head_only",
                 "whole_gap_base_only", "whole_gap_head_only", "caller_checks_match", "caller_tasks",
                 "remaining_callers", "restored_callers", "local_windows", "whole_windows")
    return (stats["manifest_sha256"] == LOCK and stats["ruleset"] == RULESET
            and stats["policy_sha256"] == POLICY and stats["strict_policy_sha256"] == STRICT
            and all(totals[k] == prior["totals"][k] for k in invariant)
            and totals["stopped"] == 0
            and all(totals[k] == stats["pairs"] for k in (
                "verified", "short_observations_match", "observations_match",
                "caller_checks_match_after_replay", "observations_and_callers_match_after_replay"))
            and totals["caller_tasks"] == totals["remaining_callers"] + totals["restored_callers"]
            and totals["restored_callers"] == totals["local_windows"] + totals["whole_windows"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--check", action="store_true", help="Require the recorded Git version and exact aggregate results")
    parser.add_argument("--previous", type=Path, help="Also run the separate 500-case short-patch comparison")
    args = parser.parse_args(argv)
    stats = replay(args.cache)
    if args.previous:
        prior = previous_cohort(args.previous)
        print(json.dumps({"previous": prior, "current": stats}, indent=2, sort_keys=True))
        if (prior["totals"]["short_observations_match"] != prior["pairs"]
                or args.check and prior != json.loads(Path(__file__).with_name("verify-experimental-4-500.json").read_bytes())):
            print("Previous-cohort replay drift", file=sys.stderr)
            return 1
    else:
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
