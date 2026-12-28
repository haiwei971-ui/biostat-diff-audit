"""Private cache in, sealed case predictions and aggregate-only report out."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile

from biostat_audit import audit
from evaluation.blind500 import encoded
from evaluation.external import checked_inputs
from evaluation.verify_evidence import measure, POLICY, STRICT
from .guard import check, digest, require


def cases(folder, control):
    data = (folder / "manifest.json").read_bytes()
    require(digest(data) == control["manifest_sha256"], "Private manifest mismatch")
    rows = json.loads(data)
    require(len(rows) == 50 and len({c["sha"] for c in rows}) == 50, "Case count drift")
    return rows


def inputs(folder, cache, control):
    for case, _, raw, full in checked_inputs(cache, cases(folder, control)):
        require(digest(raw.split(b"\n", 2)[2].removesuffix(b"\n")) == case["body_sha256"], "Body drift")
        yield case, raw, full


def run(folder, cache):
    control = check()
    totals = Counter(verified=0, stopped=0, caller_tasks=0, restored_callers=0, remaining_callers=0)
    counts = Counter()
    records = []
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Replay",
               GIT_COMMITTER_NAME="Replay", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    with tempfile.TemporaryDirectory() as temp:
        def git(*args, data=b""):
            return subprocess.run(["git", *args], cwd=temp, env=env, check=True, input=data,
                                  capture_output=True, timeout=30).stdout.strip().decode("ascii")

        git("init", "-q", "--template=")
        for case, raw, full in inputs(folder, cache, control):
            record = dict(id=case["id"])
            for mode, patch, policy in (("short", raw, POLICY), ("whole", full, STRICT)):
                try:
                    scan = audit(patch, preset="cdisc", strict_context=mode == "whole")
                except (SyntaxError, RecursionError, ValueError, OverflowError):
                    counts[mode + "_stopped"] += 1
                    record[mode] = None
                    continue
                require(scan["policy_sha256"] == policy and scan["reviewer_decision"] is None, "Policy drift")
                rows = scan["observations"]
                record[mode] = dict(observations=rows, attention=scan["attention_required"],
                                    callers=scan["unverified_callers"], hunks=scan["hunks"],
                                    parsed=scan["parsed_hunks"], status=scan["status"])
                for name, n in (("hunks", scan["hunks"]), ("parsed", scan["parsed_hunks"]),
                                ("complete", scan["hunks"] == scan["parsed_hunks"]),
                                ("attention", scan["attention_required"]), ("callers", scan["unverified_callers"]),
                                ("pairs_with_callers", bool(scan["unverified_callers"])),
                                ("review", scan["status"] == "review"),
                                ("needs_context", scan["status"] == "needs_context"),
                                ("no_signal", scan["status"] == "no_signal")):
                    counts[mode + "_" + name] += int(n)
            left, right = record["short"], record["whole"]
            if left and right:
                equal = left["observations"] == right["observations"]
                empty = not left["observations"] and not right["observations"]
                counts.update(equal=int(equal), empty_both=int(empty), nonempty_either=int(not empty),
                              nonempty_match=int(not empty and equal),
                              status_match=int(left["status"] == right["status"]),
                              equal_including_pending=int(equal and not (left["callers"] or right["callers"])))
            records.append(record)
            before, after = ((cache / (case["sha"] + ext)).read_bytes() for ext in (".before", ".source"))
            try:
                totals.update(measure(temp, before, after, git))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                totals.update(stopped=1, **{type(exc).__name__: 1})
        require(len(records) == control["cases"] == totals["verified"] + totals["stopped"], "Missing cases")
        summary = dict(schema="pharma8-engineering/1", cases=len(records), git=git("--version"),
                       manifest_sha256=control["manifest_sha256"], predictions_sha256=digest(encoded(records)),
                       rule_generation="experimental-4", short_policy=POLICY, strict_policy=STRICT,
                       context=dict(counts), git_replay=dict(totals), human_metrics=None)
    return encoded(records), summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    parser.add_argument("cache", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--seal", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    private, summary = run(args.private, args.cache)
    file = args.private / "predictions.json"
    if args.seal:
        fd = os.open(file, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(private)
    if args.check:
        require(summary == json.loads(Path(__file__).with_name("results.json").read_bytes()),
                "Aggregate replay drift")
    require(file.read_bytes() == private, "Private predictions differ")
    print(json.dumps(summary, sort_keys=True, indent=2))
    return int(bool(summary["git_replay"]["stopped"] or summary["context"].get("short_stopped")
                    or summary["context"].get("whole_stopped")))


if __name__ == "__main__":
    raise SystemExit(main())
