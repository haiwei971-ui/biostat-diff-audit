"""Rebuild expected advisory outputs from trusted inputs, never from saved findings."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import stat
from datetime import datetime

from . import __version__, audit, caller_context, coverage
from .__main__ import markdown
from .inputs import read_local
from .patch import parse
from .report_html import CSS, check, esc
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


def render(report, gaps=None, caller_rows=None):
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
    files = bundle_files(report, markdown(report), doc, gaps=gaps or None, caller_rows=caller_rows)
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
        agreement = (first["observations"] == whole["observations"]
                     and first.get("suppressed", []) == whole.get("suppressed", []))

        caller_match = caller_context.callers(first) == caller_context.callers(whole)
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
    "review_restored_context": "The missing boundaries were located. Review the original QC questions in their actual scopes.",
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
    for name, item in receipt["passes"].items():
        if "suppressed" in item:
            lines.extend(["", f"**{name}** · Suppressed findings {item['suppressed']} · "
                          f"Expired waivers {item['expired_waivers']}. See the private JSON report."])
    if "caller_replay" in receipt:
        summary = receipt["caller_replay"]
        agreement = "match" if summary["observations_and_callers_match"] else "differ"
        lines.extend(["", "## Caller context from pinned source", "",
                      f"Restored {summary['restored']} of {summary['attempted']} boundaries. "
                      f"Unresolved in primary: {summary['remaining']}.",
                      f"Ordered observations and outstanding caller checks after replay **{agreement}**.",
                      "The table above and both original checklists retain the first-pass evidence. "
                      "Only missing context can be resolved here. Review semantics separately.",
                      "", "[All caller records](primary/callers.json)", ""])
        rows = json.loads(bundles["primary"]["callers.json"])
        for row in rows[:12]:
            label = f"File {row['file_index']}, hunk {row['hunk_index']} (`{row['method']}`)"
            if row["status"] == "restored":
                a, b = row["base"], row["head"]
                lines.append(f"- {label}. Base L{a['start']}–{a['end']}, head L{b['start']}–{b['end']}. "
                             f"Strict rescan retained {row['observations']} observations.")
            else:
                detail = f" (`{row['reason']}`)" if row.get("reason") else ""
                lines.append(f"- [ ] {label}. Boundary remains unverified{detail}.")
        if len(rows) > 12:
            lines.append(f"- See the linked record for {len(rows)-12} more checks.")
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


def handoff_html(receipt, bundles):
    title = "Human review required" if receipt["attention_required"] else "No pending flags"
    patch_only = receipt["scope"] == "patch_only"
    eyebrow = "Advisory verification · Patch only" if patch_only else "Advisory verification · Two-pass Git replay"
    nav = ['<a href="#passes">Scans</a>']
    if "caller_replay" in receipt:
        nav.append('<a href="#callers">Callers</a>')
    if any("gaps.json" in files for files in bundles.values()):
        nav.append('<a href="#gaps">Gaps</a>')
    nav.extend(['<a href="#tasks">Human tasks</a>', '<a href="#evidence">Receipt</a>'])
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f'<title>Harvey · {esc(title)}</title><style>{CSS}</style></head><body><main id="top">',
        '<header><div class="brand row"><b aria-hidden="true">H</b>Harvey<span>Biostat Verification</span></div>',
        f'<nav>{"".join(nav)}</nav></header>',
        f'<section class="hero"><div class="eyebrow">{esc(eyebrow)}</div>',
        f'<h1>{esc(title)}</h1><p>Advisory only. This run cannot approve a change or replace independent review. '
        'Keep these originals unchanged and away from blind reviewers.</p><div class="stats">',
    ]
    primary = receipt["passes"]["primary"]
    if patch_only:
        stats = (
            (primary["review"], "Review findings"),
            (primary["context"], "Context requests"),
            (primary["unverified_callers"], "Caller checks"),
            (f'{primary["parsed_hunks"]}/{primary["hunks"]}', "Parsed hunks"),
        )
    else:
        after = receipt.get("caller_replay", receipt)
        stats = (
            ("match" if receipt["observations_match"] else "differ", "Observations"),
            ("match" if after["observations_and_callers_match"] else "differ",
             "After caller replay" if "caller_replay" in receipt else "With caller checks"),
            (f'{after["restored"]}/{after["attempted"]}' if "caller_replay" in receipt
             else sum(p["unverified_callers"] for p in receipt["passes"].values()),
             "Callers restored" if "caller_replay" in receipt else "Caller checks"),
            (len(receipt["next_actions"]), "Human tasks"),
        )
    for value, caption in stats:
        parts.append(f'<div><b>{esc(value)}</b><span>{esc(caption)}</span></div>')
    parts.append('</div></section>')
    if patch_only:
        parts.append('<p class="warn"><strong>Patch only</strong> &nbsp;'
                     'No whole-file comparison was possible.</p>')
    parts.append('<div class="heading" id="passes"><h2>Evidence passes</h2>'
                 '<span class="small">Open each pass offline</span></div>')
    for name, item in receipt["passes"].items():
        kind = ("review" if item["review"] else "context"
                if item["context"] or item["parsed_hunks"] < item["hunks"] else "caller")
        policy_note = ""
        if "suppressed" in item:
            policy_note = (f'<p class="warn">Suppressed findings · {item["suppressed"]} '
                           f'&nbsp; Expired waivers · {item["expired_waivers"]}</p>')
        parts.append(
            f'<article class="{kind}"><div class="row">'
            f'<span class="tag">{esc(name)} · {esc(item["status"])}</span>'
            f'<span class="location">Parsed {esc(item["parsed_hunks"])}/{esc(item["hunks"])}</span></div>'
            f'<h3>Review {esc(item["review"])} · Context {esc(item["context"])} · '
            f'Caller checks {esc(item["unverified_callers"])}</h3>{policy_note}'
            f'<p><a href="{esc(name)}/report.html">Open HTML report</a> · '
            f'<a href="{esc(name)}/qc.md">Open QC checklist</a> · '
            f'<a href="{esc(name)}/report.json">JSON</a> · '
            f'<a href="{esc(name)}/report.sarif">SARIF</a> · '
            f'<a href="{esc(name)}/SHA256SUMS">SHA256SUMS</a></p></article>'
        )
    if "caller_replay" in receipt:
        summary = receipt["caller_replay"]
        agreement = "match" if summary["observations_and_callers_match"] else "differ"
        parts.append('<div class="heading" id="callers"><h2>Caller context from pinned source</h2>'
                     '<a href="primary/callers.json">All caller records</a></div><div class="box">'
                     f'<p>Restored {esc(summary["restored"])} of {esc(summary["attempted"])} boundaries. '
                     f'Unresolved in primary: {esc(summary["remaining"])}. '
                     f'Ordered observations and outstanding caller checks after replay: '
                     f'<strong>{esc(agreement)}</strong>.</p>')
        rows = json.loads(bundles["primary"]["callers.json"])
        for row in rows[:12]:
            label = f"File {row['file_index']}, hunk {row['hunk_index']} ({row['method']})"
            if row["status"] == "restored":
                a, b = row["base"], row["head"]
                parts.append(f'<p style="margin-top:10px"><code>{esc(label)}</code> · '
                             f'Base L{esc(a["start"])}–{esc(a["end"])}, head L{esc(b["start"])}–{esc(b["end"])}. '
                             f'Strict rescan retained {esc(row["observations"])} observations.</p>')
            else:
                reason = f" ({row['reason']})" if row.get("reason") else ""
                parts.append(check(f"{label}. Boundary remains unverified{reason}."))
        if len(rows) > 12:
            parts.append(f'<p class="small" style="margin-top:12px">See primary/callers.json for '
                         f'{len(rows)-12} more checks.</p>')
        parts.append('</div>')
    if any("gaps.json" in files for files in bundles.values()):
        parts.append('<div class="heading" id="gaps"><h2>Unparsed hunks</h2>'
                     '<span class="small">No gap is automatically cleared</span></div>')
        for name, files in bundles.items():
            if "gaps.json" not in files:
                continue
            rows = json.loads(files["gaps.json"])
            parts.append(f'<div class="box" style="margin-bottom:12px">'
                         f'<p><a href="{esc(name)}/gaps.json">All {len(rows)} gaps in {esc(name)}</a>. '
                         'Endpoint hints describe the complete file.</p>')
            for row in rows[:12]:
                text = coverage.describe(row).removeprefix("- [ ] ")
                parts.append(check(text))
            if len(rows) > 12:
                parts.append(f'<p class="small" style="margin-top:12px">Inspect {len(rows)-12} more hunks '
                             f'in {esc(name)}/gaps.json.</p>')
            parts.append('</div>')
    parts.append('<div class="heading" id="tasks"><h2>Human tasks</h2>'
                 '<a href="REVIEW.md">Open REVIEW.md</a></div><div class="box">')
    if receipt["next_actions"]:
        for action in receipt["next_actions"]:
            parts.append(check(TASKS[action]))
    else:
        parts.append('<p>No pending flags within supported checks. '
                     'Follow normal independent approval procedures.</p>')
    parts.append('<p class="small" style="margin-top:14px">Temporary checks only. '
                 'Record decisions in a separate controlled copy.</p></div>')
    parts.append('<div class="heading" id="evidence"><h2>Receipt metadata</h2>'
                 '<span class="small">No source paths or snippets shown</span></div><div class="box"><dl>')
    retry = receipt.get("context_retry")
    meta = [
        ("Schema", receipt["schema"]),
        ("Version", receipt["version"]),
        ("UTC", receipt["created_utc"]),
        ("Scope", receipt["scope"]),
        ("Preset", receipt.get("preset") or "default"),
        ("Attention required", "yes" if receipt["attention_required"] else "no"),
        ("Base commit", receipt.get("base_commit")),
        ("Head commit", receipt.get("head_commit")),
        ("Context retry", f'{retry["reason"]} -> {retry["replacement"]}' if retry else None),
        ("Review Markdown SHA-256", receipt.get("review_sha256")),
    ]
    for name, item in receipt["passes"].items():
        meta.append((f"{name} patch SHA-256", item["patch_sha256"]))
        meta.append((f"{name} policy SHA-256", item["policy_sha256"]))
        meta.append((f"{name} manifest SHA-256", item["manifest_sha256"]))
    for key, value in meta:
        if value is not None:
            parts.append(f'<div><dt>{esc(key)}</dt><dd>{esc(value)}</dd></div>')
    parts.append('</dl></div><footer>Harvey · Experimental · Advisory only'
                 '<a href="#top">Back to top</a></footer></main></body></html>')
    return "\n".join(parts).encode("utf-8")


def plan(inputs, *, preset=None, policy=None, created=None, blob_reader=None):
    """Input pairs are raw diff bytes and optional resolved local Git comparison metadata."""
    reports, bundles, info = {}, {}, {}
    parsed, missing = {}, {}
    owners, caller_rows = [], []
    edits = None
    for name, (raw, comparison) in inputs.items():
        parsed[name] = list(parse(raw))
        missing[name] = {}
        report = audit(raw, preset=preset, strict_context=name == "whole", _unparsed=missing[name],
                       _observation_hunks=owners if name == "primary" else None, **(policy or {}))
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
        if blob_reader is not None and reports["primary"]["unverified_callers"]:
            try:
                caller_rows, unresolved = caller_context.replay(
                    reports["primary"], reports["whole"], parsed["primary"], parsed["whole"],
                    owners, blob_reader, preset, policy or {})
            except (ValueError, OSError, RuntimeError) as exc:
                raise VerificationError("caller_source") from exc
            restored = sum(item["status"] == "restored" for item in caller_rows)
            require(len(caller_rows) == restored + len(unresolved) == reports["primary"]["unverified_callers"])
            matched = unresolved == caller_context.callers(reports["whole"])
            state["caller_replay"] = dict(attempted=len(caller_rows), restored=restored,
                                          remaining=len(unresolved), caller_checks_match=matched,
                                          observations_and_callers_match=matched and state["observations_match"])
            if restored:
                if not unresolved and not reports["whole"]["unverified_callers"]:
                    state["next_actions"].remove("check_callers")
                state["next_actions"].append("review_restored_context")
    for name, report in reports.items():
        gaps = coverage.gap_index(parsed[name], missing[name], report["observations"], endpoints)
        files = bundles[name] = render(report, gaps, caller_rows if name == "primary" else None)
        reviews, context, callers = counts(report)
        info[name] = dict(status=report["status"], review=reviews, context=context,
                          unverified_callers=callers, parsed_hunks=report["parsed_hunks"],
                          hunks=report["hunks"], recovered_hunks=report["recovered_hunks"],
                          patch_sha256=report["patch_sha256"], policy_sha256=report["policy_sha256"],
                          gap_directions=dict(Counter(row["direction"] for row in gaps)),
                          manifest_sha256=digest(files["SHA256SUMS"]))
        if report.get("suppressed") or report.get("expired_waivers"):
            info[name].update(suppressed=len(report["suppressed"]), expired_waivers=len(report["expired_waivers"]))
    receipt = dict(schema="biostat-verification/2", version=__version__, created_utc=created,
                   scope="git_pair" if "whole" in inputs else "patch_only", preset=preset,
                   passes=info, **state)
    if "whole" in inputs:
        if "context_retry" in reports["primary"]["comparison"]:
            receipt["context_retry"] = reports["primary"]["comparison"]["context_retry"]
        for key in ("base_commit", "head_commit"):
            receipt[key] = reports["primary"]["comparison"][key]
    receipt["review_sha256"] = digest(handoff(receipt, bundles))
    receipt["review_html_sha256"] = digest(handoff_html(receipt, bundles))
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
        if record.get("schema") == "biostat-verification/2" and "version" in record:
            require("review_html_sha256" in record, "previous_verifier")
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
    directory(root, {"receipt.json", "REVIEW.md", "REVIEW.html", *bundles})
    failures = []
    if not matches(root / "REVIEW.md", handoff(receipt, bundles)):
        failures.append("REVIEW.md")
    if not matches(root / "REVIEW.html", handoff_html(receipt, bundles)):
        failures.append("REVIEW.html")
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
    write_new(root / "REVIEW.html", handoff_html(receipt, bundles))
    require(not discrepancies(root, receipt, bundles), "readback_failed")
    write_new(root / "receipt.json", encoded(receipt))
