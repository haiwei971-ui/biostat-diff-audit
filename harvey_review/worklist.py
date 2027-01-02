"""Combine redacted evidence without changing the native decisions."""
from datetime import date
from collections import defaultdict
from importlib.resources import files
import json
from biostat_audit import qc, coverage
from biostat_audit.verification import digest, TASKS
from .matching import REASONS, DELIVERY_REASONS, locations

from .purchasing import PROMPTS
from . import test_delta
from biostat_audit.patch import parse

GUIDANCE = {**REASONS, **DELIVERY_REASONS}
RECORD = "harvey-notes/3"
MAX_ITEMS = 2000
MAX_NOTES = 10_000_000
MAX_TEXT = {"reviewer": 64, "reason": 600, "reference": 160, "owner": 64, "due": 10}
STATES = ("open", "follow_up", "documented")


class ReviewLimit(ValueError):
    """The review would be incomplete. No partial queue is allowed."""


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def code_pass(raw, labels):
    # The standalone builder verifies these three modules against the published tag.
    from ai_diff_audit import cli
    if cli.VERSION != "1.7.0":
        raise ValueError("Unexpected peer engine")
    policy = cli.Policy()
    summary, findings, directives = cli.parse_and_audit_diff(
        raw.decode("utf-8"), policy.max_files, policy.max_lines, [])
    if not summary["files_changed"] or set(summary["files"]) != set(labels):
        raise ValueError("File coverage mismatch")
    kept, suppressed = cli.apply_policy(summary, findings, directives, {})
    rows = []
    for f in kept:
        rows.append(dict(rule=f.rule, priority=f.severity.lower(), line=f.line,
                         file=labels.get(f.file), waived=False))
    for f in suppressed:
        rows.append(dict(rule=f["rule"], priority=f["severity"].lower(), line=f["line"],
                         file=labels.get(f["file"]), waived=True))
    extra = []
    covered = {(x["file"], x["line"], x["rule"]) for x in rows}
    for h in parse(raw):
        if h.language != "py":
            continue
        for rule, side, line in test_delta.compare(h):
            native = {"PY-01": "TEST_ASSERTION_BYPASSED", "PY-03": "ASSERTION_WEAKENED",
                      "PY-04": "DELETED_TEST_ASSERTIONS"}.get(rule)
            if (h.file_id, 0 if rule == "PY-04" else line, native) not in covered:
                extra.append(dict(file=h.file_id, rule=rule, side=side, line=line))
    return dict(version=cli.VERSION, supplemental=extra, verdict=summary["verdict"], patch_sha256=digest(raw),
                suppressed=len(suppressed), findings=rows)


def mark_documentation(whole, code):
    # Keep every native finding and verdict. Annotate rather than waive.
    docs = {loc for h in parse(whole) for loc in test_delta.doc_lines(h)}
    for output in code.values():
        for f in output["findings"]:
            if f["rule"] == "TEST_SKIP_ADDED" and (f["file"], f["line"]) in docs:
                f["in_docstring"] = True


def collect(receipt, bundles, code, purchases):
    items = []
    by_entry = defaultdict(list)

    def add(engine, scope, rule, where, title, detail, key=None):
        if key is not None:
            if scope == "whole" and by_entry[key]:
                items[by_entry[key].pop()]["scope"] = "both"
                return
            if scope == "primary":
                by_entry[key].append(len(items))
        if len(items) >= MAX_ITEMS:
            raise ReviewLimit("Over 2,000 tasks. Review complete batches without splitting related "
                              "documents or removing exceptions. Check duplicates across batches.")
        items.append(dict(engine=engine, scope=scope, rule=rule, where=where,
                          title=title, detail=detail))

    for name, bundle in bundles.items():
        report = json.loads(bundle["report.json"])
        for row in report["observations"]:
            line = f"L{row['new_line']}" if row["new_line"] else f"old L{row['old_line'] or '?'}"
            add("Biostat", name, row["rule"], f"File {row['file_index']} · {line}",
                row["summary"], qc.TASKS[row["rule"]], ("bio", canonical(row)))
        for row in report["boundary_recovery"]:
            if row.get("caller_verified") is False or row.get("qc_check"):
                add("Biostat", name, "CALLER", f"File {row['file_index']} · hunk {row['hunk_index']}",
                    "Check enclosing call and recovered context", row.get("qc_check") or TASKS["check_callers"])
        for gap in json.loads(bundle.get("gaps.json", b"[]")):
            add("Biostat", name, "GAP", f"File {gap['file_index']} · hunk {gap['hunk_index']}",
                "Unparsed change", coverage.GUIDANCE[gap["direction"]])
        if report.get("suppressed") or report.get("expired_waivers"):
            add("Biostat", name, "WAIVERS", "Policy", "Inspect policy exceptions",
                "Check suppressed observations and expired waivers in the private evidence.")
        for row in code[name]["supplemental"]:
            add("Code", name, row["rule"], f"File {row['file']} · {row['side']} L{row['line']}",
                "Check the Python test change", test_delta.PROMPTS[row["rule"]], ("delta", canonical(row)))
        for row in code[name]["findings"]:
            label = "Patch" if not row["file"] else f"File {row['file']}"
            if row["line"]:
                label += f" · L{row['line']}"
            title = "Check inline waiver" if row["waived"] else "Review " + row["priority"] + " signal"
            detail = ("Re-run the original test and justify the revised expectation."
                      if row["rule"] == "ASSERTION_WEAKENED" else
                      "Check the indicated change in the original revision and record the outcome.")
            if row.get("in_docstring"):
                title = "Likely documentation example"
                detail = ("The full Python source puts this signal inside a docstring. "
                          "Confirm it is an example before treating it as a skipped test.")
            add("Code", name, row["rule"], label, title, detail, ("code", canonical(row)))
    if receipt:
        for action in receipt["next_actions"]:
            if action not in ("review_findings", "inspect_unparsed_hunks", "resolve_context", "check_callers"):
                add("Biostat", "comparison", action.upper(), "Cross-check", "Compare evidence", TASKS[action])
        if receipt["attention_required"] and not any(i["engine"] == "Biostat" for i in items):
            add("Biostat", "comparison", "ATTENTION", "Evidence", "Open the source checklist",
                "Inspect every pending action in the verification receipt.")
    if purchases and purchases.get("mode") == "three_way":
        for group in purchases["groups"]:
            perf = group.get("performance", {})
            rule = {"late": "D01", "overdue": "D02", "unknown": "D03"}.get(perf.get("delivery"))
            rules = list(group["rules"])
            if rule and (rule != "D03" or perf.get("due")):
                rules.append(rule)
            if not rules:
                continue
            title = " · ".join(GUIDANCE[rule][0] for rule in rules)
            if group["variance"] and group["rules"]:
                v = group["variance"]
                title = f"{v['currency']} +{v['above']} / −{v['below']} · " + title
            add("Purchasing", "three_way", " · ".join(rules), group["id"] + " · " + locations(group),
                title, " ".join(GUIDANCE[rule][1] for rule in rules))
            items[-1]["group_id"] = group["id"]
            if perf:
                items[-1]["where"] += " · " + perf["supplier"] + " · " + perf["item"]
    elif purchases:
        for row in purchases["flags"]:
            title = "Reconcile purchase line"
            if "price_variance" in row:
                title = f"Price variance · {row['currency']} {row['price_variance']}"
            add("Purchasing", "csv", " · ".join(row["rules"]), f"CSV row {row['row']}",
                title, " ".join(PROMPTS[r] for r in row["rules"]))
    for n, item in enumerate(items, 1):
        item["id"] = f"T{n:04d}"
    return items


def blank(report, pin):
    return dict(schema=RECORD, review_sha256=pin, reviewer="", entries=[
        dict(id=task["id"], status="open", outcome="", reason="", reference="", owner="", due="") for task in report["tasks"]])


def unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate key")
    return result


def check_text(s, key):
    if (not isinstance(s, str) or len(s.encode("utf-16-le")) // 2 > MAX_TEXT[key]
            or any(not ch.isprintable() and (key != "reason" or ch != "\n") for ch in s)):
        raise ValueError("Invalid note field")


def check_notes(data, expected):
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    if (not isinstance(obj, dict) or obj.keys() != expected.keys() or obj["schema"] != RECORD
            or obj["review_sha256"] != expected["review_sha256"] or not isinstance(obj["entries"], list)
            or len(obj["entries"]) != len(expected["entries"])):
        raise ValueError("Wrong review")
    check_text(obj["reviewer"], "reviewer")
    counts = dict.fromkeys(STATES, 0)
    for row, template in zip(obj["entries"], expected["entries"]):
        if (not isinstance(row, dict) or row.keys() != template.keys() or row["id"] != template["id"]
                or row["status"] not in STATES):
            raise ValueError("Invalid entry")
        if row["outcome"] not in (("confirmed", "cleared") if row["status"] == "documented" else ("",)):
            raise ValueError("Document the disposition or keep the outcome blank")
        for field in ("reason", "reference", "owner", "due"):
            check_text(row[field], field)
        if row["status"] != "open" and not all(x.strip() for x in
                                                (row["reason"], row["reference"], obj["reviewer"])):
            raise ValueError("Missing evidence or reviewer")
        if row["due"] and date.fromisoformat(row["due"]).isoformat() != row["due"]:
            raise ValueError("Expected YYYY-MM-DD")
        if row["status"] == "follow_up" and not (row["owner"].strip() and row["due"]):
            raise ValueError("Missing follow-up owner or due date")
        counts[row["status"]] += 1
    return counts


def page(report, pin):
    template = files("harvey_review").joinpath("workbench.html").read_text(encoding="utf-8")
    payload = canonical(dict(report=report, notes=blank(report, pin))).decode("ascii").replace("<", "\\u003c")
    return template.replace("__PAYLOAD__", payload).encode("utf-8")
