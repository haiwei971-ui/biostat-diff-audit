"""Untrusted inputs stay in environment variables. Only fixed output fields enter the logs."""
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from action_runner import resolve_workspace_file
from biostat_audit.patch import parse as parse_patch
from biostat_audit.reporting import as_json, write_new
from biostat_audit.sarif import sarif
from biostat_audit.verification import TASKS, digest
from biostat_audit.verify import execute, primary_diff


def run(env):
    gate = env.get("BSA_GATE", "false").lower()
    sarif_paths = env.get("BSA_SARIF_PATHS", "false").lower()
    if gate not in ("true", "false") or sarif_paths not in ("true", "false") or not env.get("BSA_BASE"):
        raise ValueError("Invalid options")
    workspace = Path(env["GITHUB_WORKSPACE"]).resolve(strict=True)
    parent = Path(tempfile.mkdtemp(dir=env["RUNNER_TEMP"], prefix="biostat-verify-")).resolve()
    if any(c in str(parent) for c in "\r\n"):
        raise ValueError("Invalid directory")
    root = parent / "run"
    flags = ["--repo=" + str(workspace)]
    if env.get("BSA_PRESET"):
        flags.append("--preset=" + env["BSA_PRESET"])
    if env.get("BSA_POLICY"):
        # Trust boundary: policy bytes come from the base revision, never
        # from the pull-request head workspace.
        name = Path(env["BSA_POLICY"])
        if name.is_absolute() or ".." in name.parts:
            raise ValueError("Expected relative policy")
        blob = subprocess.run(
            ["git", "-C", str(workspace), "show", f"{env['BSA_BASE']}:{env['BSA_POLICY']}"],
            capture_output=True, timeout=30)
        if blob.returncode != 0:
            raise ValueError("Policy file not found at the base revision")
        policy_path = parent / "base-policy.json"
        policy_path.write_bytes(blob.stdout)
        flags.append("--policy=" + str(policy_path))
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
    report_sarif = root / "primary/report.sarif"
    if sarif_paths == "true":
        raw, _ = primary_diff(workspace, first["base_commit"], first["head_commit"])
        primary_report = json.loads((root / "primary/report.json").read_bytes())
        if primary_report["patch_sha256"] != digest(raw):
            raise RuntimeError("Primary patch digest mismatch")
        file_uris = {}
        for hunk in parse_patch(raw):
            file_uris.setdefault(hunk.file_id, hunk.label)
        report_sarif = parent / "code-scanning.sarif"
        write_new(report_sarif, (as_json(sarif(primary_report, file_uris=file_uris)) + "\n").encode("utf-8"))
    attention = result["attention_required"]
    after = result.get("caller_replay", result)
    outputs = {"attention-required": str(attention).lower(),
               "observations-match": str(result["observations_match"]).lower(),
               "caller-checks-match": str(result["caller_checks_match"]).lower(),
               "observations-and-callers-match": str(result["observations_and_callers_match"]).lower(),
               "callers-restored": str(after.get("restored", 0)),
               "match-after-caller-replay": str(after["observations_and_callers_match"]).lower(),
               "receipt-sha256": result["receipt_sha256"], "review-dir": str(root),
               "review-html": str(root / "REVIEW.html"), "report-sarif": str(report_sarif)}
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
