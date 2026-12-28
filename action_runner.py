"""Composite Action entry point. Inputs are data, never shell commands."""
import os
import subprocess
from pathlib import Path
import sys
import tempfile

# Isolated mode omits the working directory. Import from the trusted action.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.inputs import read_local, check_patch
from biostat_audit.patch import parse as parse_patch
from biostat_audit.policy import load_policy, load_policy_bytes
from biostat_audit.reporting import write_bundle
from biostat_audit.repository import diff_commits
from biostat_audit.sarif import sarif


def resolve_workspace_file(workspace, value, label):
    name = Path(value)
    if not value or name.is_absolute() or ".." in name.parts:
        raise ValueError(f"Expected relative {label}")
    cur = workspace
    for part in name.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Invalid {label}")
    candidate = cur.resolve(strict=True)
    if not candidate.is_relative_to(workspace) or not candidate.is_file():
        raise ValueError(f"Invalid {label}")
    return candidate


def build(env):
    workspace = Path(env["GITHUB_WORKSPACE"]).resolve(strict=True)
    patch, base, head = (env.get(k, "") for k in ("BSA_PATCH", "BSA_BASE", "BSA_HEAD"))
    policy_arg = env.get("BSA_POLICY", "")
    whole = env.get("BSA_WHOLE_FILE", "false").lower()
    strict = env.get("BSA_STRICT", "false").lower()
    sarif_paths = env.get("BSA_SARIF_PATHS", "false").lower()
    if (bool(patch) == bool(base) or (patch and (head or whole == "true"))
            or any(flag not in ("true", "false") for flag in (whole, strict, sarif_paths))):
        raise ValueError("Invalid mode")
    comparison = None
    if patch:
        raw = read_local(resolve_workspace_file(workspace, patch, "patch"))
    else:
        raw, comparison = diff_commits(workspace, base, head or "HEAD", whole_file=whole == "true")
    check_patch(raw, env.get("BSA_PATCH_SHA256") or None)
    policy = {}
    if policy_arg:
        if base:
            # Trust boundary: read the policy from the base revision, never
            # from the pull-request head, so an author cannot weaken their
            # own review in the same change.
            name = Path(policy_arg)
            if name.is_absolute() or ".." in name.parts:
                raise ValueError("Expected relative policy")
            blob = subprocess.run(
                ["git", "-C", str(workspace), "show", f"{base}:{policy_arg}"],
                capture_output=True, timeout=30)
            if blob.returncode != 0:
                raise ValueError("Policy file not found at the base revision; "
                                 "commit it to the base branch first")
            policy = load_policy_bytes(blob.stdout)
        else:
            print("::warning::Patch mode reads the policy from the workspace. "
                  "Only use a policy file from a trusted checkout, never from "
                  "the change under review.")
            policy = load_policy(resolve_workspace_file(workspace, policy_arg, "policy"))
    report = audit(raw, preset=env.get("BSA_PRESET") or None,
                   strict_context=whole == "true" or strict == "true", **policy)
    if comparison:
        report["comparison"] = comparison
    file_uris = None
    if sarif_paths == "true":
        file_uris = {}
        for hunk in parse_patch(raw):
            file_uris.setdefault(hunk.file_id, hunk.label)
    return report, sarif(report, file_uris=file_uris)


def main():
    try:
        report, sarif_doc = build(os.environ)
        root = Path(tempfile.mkdtemp(prefix="biostat-", dir=os.environ["RUNNER_TEMP"])).resolve()
        if "\n" in str(root) or "\r" in str(root):
            raise ValueError("Invalid output directory")
        root = root / "review"
        json_path = root / "report.json"
        md_path = root / "qc.md"
        sarif_path = root / "report.sarif"
        rendered = markdown(report)
        write_bundle(root, report, rendered, sarif_doc)
        content = rendered + "\n"
        pending = report["unverified_callers"]
        attention = report["attention_required"]
        if len(content.encode("utf-8")) > 900_000:
            content = ("# Biostat review · " + report["status"] +
                       f"\n\nUnverified callers {pending}. The full checklist exceeds the summary limit. "
                       "Use the report-markdown output in this job.\n")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(content)
        outputs = {"status": report["status"], "needs-context": str(report["needs_context"]).lower(),
                   "unverified-callers": pending, "attention-required": str(attention).lower(),
                   "observation-count": len(report["observations"]), "patch-sha256": report["patch_sha256"],
                   "report-json": json_path, "report-markdown": md_path, "report-sarif": sarif_path,
                   "report-html": root / "report.html", "report-checksums": root / "SHA256SUMS"}
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            for key, value in outputs.items():
                print(f"{key}={value}", file=stream)
        print(f"Biostat QC · {report['status']} · {len(report['observations'])} observations · "
              f"{pending} unverified callers")
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, OverflowError):
        print("::error::Biostat review failed. Check input mode, local revisions, diff, expected SHA-256, limits, policy and preset.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
