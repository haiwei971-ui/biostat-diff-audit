"""pre-commit entry point: audit the staged diff, advisory only.

Exit 1 when the staged R/Python changes need attention, 0 when clean,
2 on error. The diff is read as data; nothing in it is executed.
"""
import subprocess
import sys

from .audit import audit
from .patch import LIMIT


def staged_diff():
    result = subprocess.run(
        ["git", "diff", "--cached", "--unified=3", "--", "*.R", "*.r", "*.py"],
        capture_output=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError("git diff --cached failed")
    return result.stdout


def main():
    try:
        raw = staged_diff()
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        print("biostat-diff-audit: could not read the staged diff", file=sys.stderr)
        return 2
    if not raw.strip():
        return 0
    if len(raw) > LIMIT:
        print("biostat-diff-audit: staged diff exceeds the size limit; "
              "split the commit or run the CLI on focused patches", file=sys.stderr)
        return 2
    try:
        report = audit(raw)
    except (ValueError, OverflowError):
        print("biostat-diff-audit: staged diff could not be scanned", file=sys.stderr)
        return 2
    for row in report["observations"]:
        print(f"{row['rule']} · {row['status']} · file {row['file_index']} · {row['summary']}")
    if report["unverified_callers"]:
        print(f"Unverified callers: {report['unverified_callers']}")
    return int(report["attention_required"])


if __name__ == "__main__":
    raise SystemExit(main())
