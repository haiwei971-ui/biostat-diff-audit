"""Untrusted inputs stay in environment variables. Only fixed output fields enter the logs."""
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from biostat_audit.verification import TASKS
from biostat_audit.verify import execute


def run(env):
    gate = env.get("BSA_GATE", "false").lower()
    if gate not in ("true", "false") or not env["BSA_BASE"]:
        raise ValueError("Invalid options")
    parent = Path(tempfile.mkdtemp(dir=env["RUNNER_TEMP"], prefix="biostat-verify-")).resolve()
    if any(c in str(parent) for c in "\r\n"):
        raise ValueError("Invalid directory")
    root = parent / "run"
    flags = ["--repo=" + env["GITHUB_WORKSPACE"]]
    if env.get("BSA_PRESET"):
        flags.append("--preset=" + env["BSA_PRESET"])
    first, code = execute(flags + ["--base=" + env["BSA_BASE"], "--head=" + env.get("BSA_HEAD", "HEAD"),
                                   "--out", str(root)])
    if code == 2:
        print("::error::Biostat verification stopped. " + first["message"])
        return 2

    # Recompute from immutable commit IDs even when HEAD has advanced.
    result, checked = execute(flags + ["--base=" + first["base_commit"], "--head=" + first["head_commit"],
                                       "--check", str(root), "--receipt-sha256", first["receipt_sha256"]])
    if checked != code or result != {**first, "operation": "verified"}:
        print("::error::Biostat replay did not match. Retain the original evidence for investigation.")
        return 2
    attention = result["attention_required"]
    after = result.get("caller_replay", result)
    outputs = {"attention-required": str(attention).lower(),
               "observations-match": str(result["observations_match"]).lower(),
               "caller-checks-match": str(result["caller_checks_match"]).lower(),
               "observations-and-callers-match": str(result["observations_and_callers_match"]).lower(),
               "callers-restored": str(after.get("restored", 0)),
               "match-after-caller-replay": str(after["observations_and_callers_match"]).lower(),
               "receipt-sha256": result["receipt_sha256"], "review-dir": str(root)}
    with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        print("## Biostat verification\n", file=stream)
        print("Evidence replay matched. " + ("**Human review required.**" if attention
              else "No pending flags. No automatic approval."), file=stream)
        print("\n| Pass | Review | Context | Caller checks | Parsed hunks |", file=stream)
        print("| --- | ---: | ---: | ---: | ---: |", file=stream)
        for name, data in result["passes"].items():
            print(f"| {name} | {data['review']} | {data['context']} | {data['unverified_callers']} "
                  f"| {data['parsed_hunks']}/{data['hunks']} |", file=stream)
        print("\nOrdered observations match: " + outputs["observations-match"] +
              ". Caller checks match: " + outputs["caller-checks-match"] + ".", file=stream)
        if "caller_replay" in result:
            print(f"\nRestored {after['restored']}/{after['attempted']} caller boundaries. "
                  "Observations and outstanding caller checks match after replay: "
                  + outputs["match-after-caller-replay"] + ". Review private primary/callers.json.", file=stream)
        for name, data in result["passes"].items():
            if data["gap_directions"]:
                counts = ", ".join(f"{k}={v}" for k, v in data["gap_directions"].items())
                print(f"\nUnparsed hunks ({name}): {counts}. See private {name}/gaps.json.", file=stream)
        for task in result["next_actions"]:
            print("\n- " + TASKS[task], file=stream)
        print("\nReceipt SHA-256 `" + result["receipt_sha256"] + "`", file=stream)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in outputs.items():
            print(f"{key}={value}", file=stream)
    if attention:
        print("::warning::Human review is pending. See the verification summary.")
    return int(attention and gate == "true")


if __name__ == "__main__":
    try:
        raise SystemExit(run(os.environ))
    except (OSError, KeyError, ValueError, RuntimeError):
        print("::error::Check the workspace, inputs and runner output directories.")
        raise SystemExit(2)
