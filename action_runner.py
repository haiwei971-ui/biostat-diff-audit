"""Composite Action entry point. Inputs are data, never shell commands."""
import json
import os
from pathlib import Path
import sys
import tempfile

# Isolated mode omits the working directory. Import from the trusted action.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.patch import LIMIT, parse as parse_patch
from biostat_audit.repository import diff_commits
from biostat_audit.sarif import sarif


def build(env):
    workspace = Path(env["GITHUB_WORKSPACE"]).resolve(strict=True)
    patch, base, head = (env.get(k, "") for k in ("BSA_PATCH", "BSA_BASE", "BSA_HEAD"))
    whole = env.get("BSA_WHOLE_FILE", "false").lower()
    strict = env.get("BSA_STRICT", "false").lower()
    sarif_paths = env.get("BSA_SARIF_PATHS", "false").lower()
    if (bool(patch) == bool(base) or (patch and (head or whole == "true"))
            or any(flag not in ("true", "false") for flag in (whole, strict, sarif_paths))):
        raise ValueError("Invalid mode")
    comparison = None
    if patch:
        name = Path(patch)
        if name.is_absolute() or ".." in name.parts:
            raise ValueError("Expected relative patch")
        candidate = (workspace / name).resolve(strict=True)
        if not candidate.is_relative_to(workspace) or not candidate.is_file():
            raise ValueError("Invalid patch")
        with candidate.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    else:
        raw, comparison = diff_commits(workspace, base, head or "HEAD", whole_file=whole == "true")
    report = audit(raw, preset=env.get("BSA_PRESET") or None,
                   strict_context=whole == "true" or strict == "true")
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
        json_path = root / "report.json"
        md_path = root / "qc.md"
        sarif_path = root / "report.sarif"
        content = markdown(report) + "\n"
        json_path.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        md_path.write_text(content, encoding="utf-8")
        sarif_path.write_text(json.dumps(sarif_doc, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        pending = report["unverified_callers"]
        attention = bool(report["observations"] or pending or report["parsed_hunks"] < report["hunks"])
        if len(content.encode("utf-8")) > 900_000:
            content = ("# Biostat review · " + report["status"] +
                       f"\n\nUnverified callers {pending}. The full checklist exceeds the summary limit. "
                       "Use the report-markdown output in this job.\n")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(content)
        outputs = {"status": report["status"], "needs-context": str(report["needs_context"]).lower(),
                   "unverified-callers": pending, "attention-required": str(attention).lower(),
                   "observation-count": len(report["observations"]), "patch-sha256": report["patch_sha256"],
                   "report-json": json_path, "report-markdown": md_path, "report-sarif": sarif_path}
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            for key, value in outputs.items():
                print(f"{key}={value}", file=stream)
        print(f"Biostat QC · {report['status']} · {len(report['observations'])} observations · "
              f"{pending} unverified callers")
        return 0
    except (OSError, ValueError, KeyError, RecursionError, OverflowError):
        print("::error::Biostat review failed. Check input mode, local revisions, diff, limits and preset.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
