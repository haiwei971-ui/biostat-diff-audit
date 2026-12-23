"""Print an advisory report. Never execute source or open paths found in a diff."""
import argparse
import json
import sys
from pathlib import Path

from .audit import audit
from .patch import LIMIT


def markdown(report):
    if report["status"] == "error":
        return "# Biostat review failed\n\n" + report["message"]
    lines = [
        "# Biostat review · " + report["status"],
        "", f"Advisory only · {report['ruleset']} · {report['created_utc']}",
        "", f"Parsed hunks {report['parsed_hunks']}/{report['hunks']} · Files {report['files']}",
        "", f"Patch SHA-256 \u0060{report['patch_sha256']}\u0060",
        "", f"Policy SHA-256 \u0060{report['policy_sha256']}\u0060",
    ]
    for row in report["observations"]:
        line = row["new_line"] or "n/a"
        lines.extend(["", f"## {row['rule']} · {row['status']} · file {row['file_index']} · line {line}",
                      "", row["summary"], "", row["question"]])
    lines += ["", "Scope is limited to supported changes. Human review is pending."]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", nargs="?", default="-", help="UTF-8 unified diff, or - for stdin")
    parser.add_argument("--format", choices=("json", "markdown"), default="markdown")
    parser.add_argument("--protected-root", action="append", help="Repeatable. Replaces inputs")
    parser.add_argument("--frame", action="append", help="Repeatable. Replaces frame and df")
    args = parser.parse_args()
    try:
        if args.patch == "-":
            raw = sys.stdin.buffer.read(LIMIT + 1)
        else:
            with Path(args.patch).open("rb") as stream:
                raw = stream.read(LIMIT + 1)
        report = audit(raw, roots=args.protected_root or ("inputs",), frames=args.frame or ("frame", "df"))
    except (ValueError, OSError, RecursionError, OverflowError):
        report = {"status": "error", "message": "Check input access, unified diff syntax, limits and policy."}
    print(json.dumps(report, indent=2, allow_nan=False) if args.format == "json" else markdown(report))
    return 2 if report["status"] == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
