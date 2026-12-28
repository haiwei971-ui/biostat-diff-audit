"""Rebuild expected advisory outputs from trusted inputs, never from saved findings."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import stat
from datetime import datetime

from . import __version__, audit, coverage
from .__main__ import markdown
from .inputs import read_local
from .patch import parse
from .reporting import as_json, bundle_files, counts, write_new
from .sarif import sarif


class VerificationError(ValueError):
    """Only fixed, public error codes cross the command boundary."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, code="contract_failed"):
    if not condition:
        raise VerificationError(code)


def check_scan(raw, report, parsed=None):
    """Derive coverage, identities and pending work independently of the top-level flags."""
    paths = {}
    hunks = 0
    edits = []
    for h in (parse(raw) if parsed is None else parsed):
        hunks += 1
        paths.setdefault(h.file_id, digest(h.label.encode("utf-8")))
        for side, source, start, changed in (("-", h.old, h.old_start, h.removed),
                                              ("+", h.new, h.new_start, h.added)):
            if changed:
                lines = source.split("\n")
                edits.extend((h.file_id, side, i, lines[i-start]) for i in sorted(changed))
    require(report["files"] == len(paths) and report["hunks"] == hunks > 0)
    require(report["file_digests"] == [dict(file_index=i, path_sha256=d) for i, d in paths.items()])
    require(report["patch_sha256"] == digest(raw) and report["reviewer_decision"] is None)
    require(report["mode"] == "advisory")
    require(0 <= report["recovered_hunks"] <= report["parsed_hunks"] <= hunks)
    for row in report["observations"]:
        require(row["file_index"] in paths and row["status"] in ("review", "needs_context"))
    for entry in report["boundary_recovery"]:
        require(entry["file_index"] in paths and 1 <= entry["hunk_index"] <= hunks)
    callers = sum(item.get("caller_verified") is False for item in report["boundary_recovery"])
    reviews, context, pending = counts(report)
    missing = hunks - report["parsed_hunks"]
    require(pending == callers)
    require(report["status"] == ("review" if reviews else "needs_context" if context else "no_signal"))
    require(report["needs_context"] is bool(context))
    require(report["attention_required"] is bool(reviews or context or callers or missing))
    return sorted(edits)


def render(report, gaps=None):
    """Check the machine outputs and the human queue before accepting a run."""
    doc = sarif(report)
    run, = doc["runs"]
    for key in ("status", "needs_context", "attention_required", "unverified_callers",
                "hunks", "parsed_hunks", "patch_sha256", "policy_sha256", "reviewer_decision"):
        require(run["properties"][key] == report[key])
    require(len(run["results"]) == len(report["observations"]))
    for finding, row in zip(run["results"], report["observations"]):
        require(finding["ruleId"] == row["rule"])
        require(all(finding["properties"][k] == row[k]
                    for k in ("file_index", "status", "priority", "old_line", "new_line")))
        location = finding["locations"][0]["physicalLocation"]
        require(location["artifactLocation"]["uri"] == f"file-{row['file_index']}")
        require(location.get("region", {}).get("startLine") == (row["new_line"] or row["old_line"] or None))
    files = bundle_files(report, markdown(report), doc, gaps=gaps or None)
    require(files["report.html"].count(b"<article") ==
            len(report["observations"]) + report["unverified_callers"])
    require(b"## QC checklist" in files["qc.md"])
    for name in ("report.html", "qc.md"):
        for key in ("patch_sha256", "policy_sha256"):
            require(report[key].encode("ascii") in files[name])
    return files


def decision(reports):
    """Never erase an earlier signal when complete context becomes available."""
    first = reports["primary"]
    whole = reports.get("whole")
    agreement = caller_match = None
    if whole is not None:
        require(first["file_digests"] == whole["file_digests"], "different_files")
        for key in ("base_commit", "head_commit"):
            require(first["comparison"][key] == whole["comparison"][key], "different_commits")
        require(whole["comparison"]["whole_file"] is True and whole["context_mode"] == "strict")
        agreement = first["observations"] == whole["observations"]

        def callers(report):
            return [entry for entry in report["boundary_recovery"] if entry.get("caller_verified") is False]

        caller_match = callers(first) == callers(whole)
    actions = []
    if first.get("comparison", {}).get("context_retry"):
        actions.append("inspect_context_retry")
    if agreement is False:
        actions.append("compare_observations")
    if any(r["parsed_hunks"] < r["hunks"] for r in reports.values()):
        actions.append("inspect_unparsed_hunks")
    if any(r["unverified_callers"] for r in reports.values()):
        actions.append("check_callers")
    if any(r["needs_context"] for r in reports.values()):
        actions.append("resolve_context")
    if any(r["status"] == "review" for r in reports.values()):
        actions.append("review_findings")
    if whole is None and first["recovered_hunks"]:
        actions.append("check_recovered_boundaries")
    require(bool(actions) or not any(r["attention_required"] for r in reports.values()))
    return dict(observations_match=agreement, caller_checks_match=caller_match,
                observations_and_callers_match=agreement and caller_match, attention_required=bool(actions),
                next_actions=actions, reviewer_decision=None)


TASKS = {
    "inspect_context_retry": "Git returned overlapping function hunks. Inspect the three-line retry against the whole file.",
    "compare_observations": "Review both lists in order. Record the reason for any discrepancy before deciding.",
    "inspect_unparsed_hunks": "Inspect uncovered ranges in both original revisions. Preserve unresolved gaps.",
    "check_callers": "Find the unverified callers and check each enclosing call, even if the rule list is empty.",
    "resolve_context": "Obtain the missing context and record whether it changes the interpretation.",
    "review_findings": "Compare the flagged edits with the analysis plan and retain supporting evidence.",
    "check_recovered_boundaries": "Check inferred boundaries in complete source or repeat with a trusted Git pair.",
}


def handoff(receipt, bundles):
    title = "Human review required" if receipt["attention_required"] else "No pending flags"
    lines = ["# " + title, "", "Advisory only. This run cannot approve a change or replace independent review.", ""]
    if receipt["scope"] == "patch_only":
        lines.append("**Patch only.** No whole-file comparison was possible.")
    else:
        match = "match" if receipt["observations_match"] else "differ"
        callers = "match" if receipt["caller_checks_match"] else "differ"
        lines.extend([f"Ordered observations **{match}**. Caller checks **{callers}**.", "",
                      f"Base `{receipt['base_commit']}`", "", f"Head `{receipt['head_commit']}`"])
    lines.extend(["", "## Evidence", "",
                  "| Scan | Review | Context | Caller checks | Parsed hunks | Checklist |",
                  "| --- | ---: | ---: | ---: | ---: | --- |"])
    for name, item in receipt["passes"].items():
        lines.append(f"| [{name}]({name}/report.html) | {item['review']} | {item['context']} | "
                     f"{item['unverified_callers']} | {item['parsed_hunks']}/{item['hunks']} | "
                     f"[Open QC]({name}/qc.md) |")
    for name, files in bundles.items():
        if "gaps.json" not in files:
            continue
        # Only freshly computed files enter this function, never the saved copy.
        rows = json.loads(files["gaps.json"])
        lines.extend(["", f"## Unparsed hunks in {name}", "",
                      f"[All {len(rows)} gaps]({name}/gaps.json). Observation numbers refer to this scan.",
                      "Endpoint hints describe the complete file. R delimiter balance cannot prove valid syntax.",
                      "A file-level problem can be outside the visible edit. No gap is automatically cleared.", ""])
        lines.extend(coverage.describe(row) for row in rows[:12])
        if len(rows) > 12:
            lines.append(f"- [ ] Inspect {len(rows)-12} more hunks in the linked gap list.")
    if receipt["next_actions"]:
        lines.extend(["", "## Human tasks", ""])
        lines.extend("- [ ] " + TASKS[action] for action in receipt["next_actions"])
    lines.extend(["", "Keep these originals unchanged. Record decisions in a separate controlled copy.",
                  "Keep the reports and receipt away from blind reviewers.", ""])
    return "\n".join(lines).encode("utf-8")


def plan(inputs, *, preset=None, policy=None, created=None):
    """Input pairs are raw diff bytes and optional resolved local Git comparison metadata."""
    reports, bundles, info = {}, {}, {}
    parsed, missing = {}, {}
    edits = None
    for name, (raw, comparison) in inputs.items():
        parsed[name] = list(parse(raw))
        missing[name] = {}
        report = audit(raw, preset=preset, strict_context=name == "whole", _unparsed=missing[name], **(policy or {}))
        if comparison:
            report["comparison"] = comparison
        current = check_scan(raw, report, parsed[name])
        require(len(missing[name]) == report["hunks"] - report["parsed_hunks"])
        if edits is not None:
            require(current == edits, "different_edits")
        edits = current
        if created is None:
            created = report["created_utc"]
        report["created_utc"] = created
        reports[name] = report
    state = decision(reports)
    endpoints = {}
    if "whole" in inputs:
        require(coverage.compatible(parsed["primary"], parsed["whole"]), "different_context")
        affected = {parsed[name][i-1].file_id for name, indices in missing.items() for i in indices}
        endpoints = {h.file_id: coverage.inspect(h) for h in parsed["whole"] if h.file_id in affected}
    for name, report in reports.items():
        gaps = coverage.gap_index(parsed[name], missing[name], report["observations"], endpoints)
        files = bundles[name] = render(report, gaps)
        reviews, context, callers = counts(report)
        info[name] = dict(status=report["status"], review=reviews, context=context,
                          unverified_callers=callers, parsed_hunks=report["parsed_hunks"],
                          hunks=report["hunks"], recovered_hunks=report["recovered_hunks"],
                          patch_sha256=report["patch_sha256"], policy_sha256=report["policy_sha256"],
                          gap_directions=dict(Counter(row["direction"] for row in gaps)),
                          manifest_sha256=digest(files["SHA256SUMS"]))
    receipt = dict(schema="biostat-verification/2", version=__version__, created_utc=created,
                   scope="git_pair" if "whole" in inputs else "patch_only", preset=preset,
                   passes=info, **state)
    if "whole" in inputs:
        if "context_retry" in reports["primary"]["comparison"]:
            receipt["context_retry"] = reports["primary"]["comparison"]["context_retry"]
        for key in ("base_commit", "head_commit"):
            receipt[key] = reports["primary"]["comparison"][key]
    receipt["review_sha256"] = digest(handoff(receipt, bundles))
    return receipt, bundles


def encoded(receipt):
    return (as_json(receipt) + "\n").encode("utf-8")


def directory(path, allowed):
    require(stat.S_ISDIR(path.lstat().st_mode), "unsafe_layout")
    for child in path.iterdir():
        if child.name == ".DS_Store" and stat.S_ISREG(child.lstat().st_mode):
            continue
        require(child.name in allowed, "unsafe_layout")


def read_receipt(root, pin):
    """Use only the original clock value for replay. Compare every other byte to a fresh run."""
    try:
        require(stat.S_ISDIR(root.lstat().st_mode), "unsafe_layout")
        raw = read_local(root / "receipt.json", 16_384, follow_links=False)
        require(len(raw) <= 16_384, "receipt_invalid")
        if pin is not None:
            require(digest(raw) == pin.lower(), "receipt_digest")
        record = json.loads(raw.decode("utf-8"))
        created = record["created_utc"]
        require(record.get("schema") != "biostat-verification/1", "previous_schema")
        require(isinstance(created, str) and created.endswith("+00:00")
                and datetime.strptime(created, "%Y-%m-%dT%H:%M:%S%z").isoformat() == created,
                "receipt_invalid")
        return raw, created
    except VerificationError:
        raise
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError) as exc:
        raise VerificationError("receipt_invalid") from exc


def matches(path, data):
    try:
        require(stat.S_ISREG(path.lstat().st_mode), "unsafe_layout")
        return read_local(path, len(data), follow_links=False) == data
    except FileNotFoundError:
        return False


def discrepancies(root, receipt, bundles):
    """No discovered file, manifest entry or saved path is used as an input instruction."""
    directory(root, {"receipt.json", "REVIEW.md", *bundles})
    failures = [] if matches(root / "REVIEW.md", handoff(receipt, bundles)) else ["REVIEW.md"]
    for name, files in bundles.items():
        folder = root / name
        try:
            directory(folder, files)
        except FileNotFoundError:
            failures.append(name)
            continue
        for leaf, data in files.items():
            if not matches(folder / leaf, data):
                failures.append(name + "/" + leaf)
    return failures


def save(root, receipt, bundles):
    """The receipt is a completion marker. Leave an interrupted run unsealed for inspection."""
    root = Path(root)
    root.mkdir(mode=0o700)
    for name, files in bundles.items():
        folder = root / name
        folder.mkdir(mode=0o700)
        for leaf, data in files.items():
            write_new(folder / leaf, data)
    write_new(root / "REVIEW.md", handoff(receipt, bundles))
    require(not discrepancies(root, receipt, bundles), "readback_failed")
    write_new(root / "receipt.json", encoded(receipt))
