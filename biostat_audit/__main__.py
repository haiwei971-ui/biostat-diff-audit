"""Print an advisory report. Never execute source or open paths found in a diff."""
import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .audit import audit
from .inputs import read_local, check_patch
from .patch import InvalidDiff, LIMIT, parse as parse_patch
from .reporting import as_json, summary, write_bundle
from .report_html import html_report
from .policy import load_policy
from .waivers import BASELINE_LIMIT, baseline_document, load_baseline
from .repository import diff_commits
from .qc import checklist
from .sarif import sarif


def markdown(report):
    if report["status"] == "error":
        return "# Biostat review failed\n\n" + report["message"]
    lines = [
        "# Biostat review · " + report["status"],
        "", f"Advisory only · {report['ruleset']} · {report['created_utc']}",
        "", f"**Attention required · {'yes' if report['attention_required'] else 'no'}**"
            f" · Observations {len(report['observations'])} · Unverified callers {report['unverified_callers']}",
        "", f"Parsed hunks {report['parsed_hunks']}/{report['hunks']} · Files {report['files']}",
        "", f"Patch SHA-256 \u0060{report['patch_sha256']}\u0060",
        "", f"Policy SHA-256 \u0060{report['policy_sha256']}\u0060",
    ]
    if "after_sha256" in report:
        lines += ["", f"Verified after-image SHA-256 {report['after_sha256']}"]
    for move in report.get("moved_tests", []):
        lines += ["", f"Unchanged test moved in file {move['file_index']} from old line "
                  f"{move['old_line']} to new line {move['new_line']}."]
    if "comparison" in report:
        c = report["comparison"]
        scope = "whole-file context" if c.get("whole_file") else "function context"
        if c.get("context_retry"):
            scope = "three-line context after overlapping Git function hunks"
        lines += ["", f"Git commits {c['base_commit']} to {c['head_commit']} · {scope}"]
    lines += ["", "Parser mode " + report["context_mode"]]
    if report.get("preset"):
        lines += ["", "Review preset " + report["preset"]]
    if report["boundary_recovery"]:
        if report["recovered_hunks"]:
            lines += ["", f"Boundary recovery used for {report['recovered_hunks']} hunks."]
        pending = sum(item.get("caller_verified") is False for item in report["boundary_recovery"])
        if pending:
            lines += ["", f"**Unverified callers in {pending} hunks.** Check the full calls before sign-off.", ""]
        for item in report["boundary_recovery"]:
            note = ""
            if item.get("evidence") == "confidence-default":
                note = f" · matching confidence level at new line {item['new_line']}"
            elif item.get("evidence") == "paired-model-assignment":
                note = " · model assignment paired across functions"
            elif item.get("evidence") == "verified-comparison-option":
                note = " · verified equality assertion with changed attribute comparison"
            elif item.get("evidence") == "verified-function-boundaries":
                note = " · verified enclosing function definitions"
            elif item.get("evidence") == "verified-unchanged-join":
                note = f" · unchanged join at old line {item['unchanged_old_line']}, separate addition at new line {item['new_line']}"
            elif item.get("evidence") == "verified-frame-option":
                note = " · check stringsAsFactors and expected column types"
            elif item.get("evidence") == "verified-registration-list":
                note = " · check the changed model registration settings"
            if "supporting_hunks" in item:
                peers = ", ".join(map(str, item["supporting_hunks"]))
                note += f" · {item['evidence']} · supporting hunks {peers} · caller unverified"
            elif "qc_check" in item:
                note += f" · {item['evidence']} · caller unverified"
            if item.get("unverified_scope"):
                note += " · enclosing call still unknown"
                for side in ("old", "new"):
                    if item.get(side+"_line"):
                        note += f" · {side} line {item[side+'_line']}"
            if item.get("evidence") == "warning-handler-transfer":
                note += f" · skip at old line {item['old_line']} and new line {item['new_line']}"
            if "candidate_old_lines" in item:
                note += " · possible previous lines " + ", ".join(map(str, item["candidate_old_lines"]))
            if "verified_prefix_lines" in item:
                note += f" · {item['verified_prefix_lines']} verified preceding lines"
            if "ambiguous_model" in item:
                group = item["ambiguous_model"]
                note += f" · function boundary {group['old_boundary']} to {group['new_boundary']}"
            lines.append(f"- Hunk {item['hunk_index']} · {item['method']}{note}")
    for row in report["observations"]:
        line = row["new_line"] or ("old " + str(row["old_line"]) if row["old_line"] else "n/a")
        lines.extend(["", f"## {row['rule']} · {row['status']} · file {row['file_index']} · line {line}",
                      "", row["summary"], "", row["question"]])
    if report.get("suppressed"):
        lines += ["", f"Suppressed by waiver/baseline: {len(report['suppressed'])} observation(s)."]
    for waiver in report.get("expired_waivers", []):
        lines += ["", f"Expired waiver no longer applies: {waiver['rule']} "
                      f"(expired {waiver['expires']}). Renew or remove it in the policy file."]
    lines.extend(checklist(report))
    return "\n".join(lines)


ERRORS = {
    "input_file": "Use a readable regular patch file or pipe a diff to stdin with -.",
    "repository": "Check the trusted Git root, both local commits and a nonempty diff within the size limit.",
    "patch_limit": "Split the diff into complete file changes of at most 2,000,000 bytes each.",
    "empty_patch": "Empty patch. Check the two revisions and regenerate the diff.",
    "patch_digest": "Patch SHA-256 mismatch or invalid digest. Verify the exact bytes against the trusted original.",
    "patch_format": "Regenerate a UTF-8 unified diff. Check headers, hunk counts, file names and line limits.",
    "source": "Check the target R file, its SHA-256 and alignment with every hunk of one modified file.",
    "policy": "Check JSON scope and waivers. Use current 64-character fingerprints. Limit 65,536 bytes.",
    "baseline": "Use a trusted biostat-baseline/2 within 1 MiB. Re-review older findings. Read and write separately.",
    "analysis": "Review failed. Check the patch and retry with smaller complete file changes.",
    "sarif_paths": "Use repository-relative paths without traversal or omit --sarif-paths.",
    "report_dir": "Choose a new report directory under an existing writable parent and check free space.",
}


def _run():
    parser = argparse.ArgumentParser(
        prog="biostat-diff-audit", description=__doc__, allow_abbrev=False,
        epilog="Example: python3 -m biostat_audit examples/survival.diff --report-dir qc-run. "
               "Exit 0 on success, 1 for an explicit --fail-on match, 2 on error.")
    parser.add_argument("--version", action="version", version=f"biostat-diff-audit {__version__}")
    parser.add_argument("patch", nargs="?", help="UTF-8 unified diff, or - for stdin")
    parser.add_argument("--format", choices=("json", "markdown", "sarif", "html", "summary"),
                        help="Stdout format. Markdown by default, summary with --report-dir")
    parser.add_argument("--report-dir", type=Path, help="Create a new private directory with four reports and digests")
    parser.add_argument("--patch-sha256", help="Check exact diff bytes against a trusted SHA-256 before scanning")
    parser.add_argument("--fail-on", choices=("review", "attention"),
                        help="Exit 1 on review findings or on any pending work, including incomplete coverage")
    parser.add_argument("--policy", type=Path, help="Trusted JSON policy file defining scope lists and waivers")
    parser.add_argument("--baseline", type=Path,
                        help="Trusted baseline JSON; only observations not in it are reported as new")
    parser.add_argument("--write-baseline", type=Path,
                        help="Write current observation fingerprints to this new baseline file")
    parser.add_argument("--sarif-paths", action="store_true",
                        help="Include relative patch paths in SARIF artifactLocation.uri (opt-in)")
    parser.add_argument("--protected-root", action="append", help="Repeatable. Replaces inputs")
    parser.add_argument("--frame", action="append", help="Repeatable. Replaces frame and df")
    parser.add_argument("--denominator", action="append", help="Repeatable. Replaces denom and denominator")
    parser.add_argument("--analysis-column", action="append", help="Repeatable. Replaces score")
    parser.add_argument("--filter-name", action="append", help="Repeatable. Replaces keep and eligible")
    parser.add_argument("--window-name", action="append", help="Repeatable. Replaces in_window")
    parser.add_argument("--strict-context", action="store_true", help="Disable paired boundary recovery")
    parser.add_argument("--coverage-detail", action="store_true",
                        help="Report unsupported/binary files one by one instead of aggregated")
    parser.add_argument("--after-image", type=Path, help="Trusted target R source for a single file patch")
    parser.add_argument("--after-sha256", help="Expected SHA-256 of the target file bytes")
    parser.add_argument("--repo", type=Path, help="Trusted local Git repository root")
    parser.add_argument("--whole-file", action="store_true",
                        help="Compare complete changed files in --repo mode with strict parsing")
    parser.add_argument("--base", help="Base commit for --repo")
    parser.add_argument("--head", help="Target commit for --repo, defaults to HEAD")
    parser.add_argument("--preset", choices=("cdisc",), help="Review statistical dataset references")
    parser.add_argument("--local-index", action="store_true",
                        help="Print local file_index-to-path mapping to stderr (does not enable --sarif-paths)")
    args = parser.parse_args()
    if args.repo is not None:
        if args.patch is not None or not args.base:
            parser.error("--repo requires --base and cannot take a separate patch")
    elif args.base is not None or args.head is not None or args.whole_file:
        parser.error("--base, --head and --whole-file require --repo")
    if (args.after_image is None) != (args.after_sha256 is None):
        parser.error("--after-image and --after-sha256 must be used together")
    if args.after_image is not None and (args.repo or args.strict_context):
        parser.error("--after-image requires default patch mode")
    if args.sarif_paths and args.format != "sarif" and args.report_dir is None:
        parser.error("--sarif-paths requires --format sarif or --report-dir")
    if args.patch is None and args.repo is None and sys.stdin.isatty():
        parser.print_help(sys.stderr)
        return 2
    mode = args.format or ("summary" if args.report_dir else "markdown")
    comparison = None
    stage = "input_file"
    try:
        if args.repo is not None:
            stage = "repository"
            raw, comparison = diff_commits(args.repo, args.base, args.head or "HEAD",
                                           whole_file=args.whole_file)
        elif args.patch in (None, "-"):
            raw = sys.stdin.buffer.read(LIMIT + 1)
        else:
            raw = read_local(args.patch)
        stage = "patch_limit"
        if len(raw) > LIMIT:
            raise ValueError
        stage = "empty_patch"
        if not raw.removeprefix(b"\xef\xbb\xbf").strip():
            raise ValueError
        stage = "patch_digest"
        check_patch(raw, args.patch_sha256)
        stage = "patch_format"
        raw.decode("utf-8-sig")
        image = None
        if args.after_image is not None:
            stage = "source"
            image = read_local(args.after_image)
        stage = "policy"
        policy_file = load_policy(args.policy) if args.policy is not None else {}
        supplied = dict(roots=args.protected_root, frames=args.frame, denominators=args.denominator,
                        columns=args.analysis_column, filters=args.filter_name, windows=args.window_name)
        merged = {**policy_file, **{k: v for k, v in supplied.items() if v is not None}}
        if args.baseline is not None:
            stage = "baseline"
            if args.write_baseline is not None:
                raise ValueError("Conflicting baseline modes")
            merged["baseline"] = load_baseline(args.baseline)
        stage = "source" if image is not None else "policy" if merged else "analysis"
        report = audit(raw, strict_context=args.strict_context or args.whole_file,
                       coverage_detail=args.coverage_detail,
                       preset=args.preset, after_image=image, after_sha256=args.after_sha256, **merged)
        if comparison:
            report["comparison"] = comparison
        labels = {}
        if args.local_index or args.sarif_paths:
            for hunk in parse_patch(raw):
                labels.setdefault(hunk.file_id, hunk.label)
        if mode == "sarif" or args.report_dir:
            stage = "sarif_paths" if args.sarif_paths else "analysis"
            document = sarif(report, file_uris=labels if args.sarif_paths else None)
        stage = "analysis"
        if mode == "json":
            output = as_json(report)
        elif mode == "sarif":
            output = as_json(document)
        elif mode == "summary":
            output = summary(report)
        elif mode == "html":
            output = html_report(report)
        else:
            output = markdown(report)
        if args.write_baseline is not None:
            stage = "baseline"
            from .reporting import write_new
            # Do not silently promote a temporary waiver to permanent acceptance.
            data = (as_json(baseline_document(report["observations"])) + "\n").encode()
            if len(data) > BASELINE_LIMIT:
                raise ValueError("Baseline exceeds size limit")
            stage = "report_dir"
            write_new(args.write_baseline, data)
        if args.report_dir:
            stage = "report_dir"
            write_bundle(args.report_dir, report, markdown(report), document)
            if mode == "summary":
                output += "\nSaved report.html, qc.md, report.json, report.sarif and SHA256SUMS."
    except (ValueError, OSError, RuntimeError, OverflowError) as exc:
        if isinstance(exc, InvalidDiff):
            stage = "patch_format"
        error = {"status": "error", "code": stage, "message": ERRORS[stage]}
        print(as_json(error) if mode in ("json", "sarif") else markdown(error))
        return 2
    if args.local_index:
        for index, label in labels.items():
            print(f"# file {index}\t{label}", file=sys.stderr)
    print(output)
    return int((args.fail_on == "review" and report["status"] == "review")
               or (args.fail_on == "attention" and report["attention_required"]))


def main():
    # An HTML or Markdown file redirected from a non-UTF-8 terminal must stay readable.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        status = _run()
        sys.stdout.flush()
        return status
    except OSError:
        # A closed consumer or full output device is never a successful scan.
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
