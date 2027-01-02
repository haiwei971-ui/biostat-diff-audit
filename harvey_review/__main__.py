"""Harvey BioStat Review. Review code changes and reconcile purchasing exports. Output is advisory."""
import argparse
from importlib.resources import files
import csv
import json
from pathlib import Path
import sys
import subprocess

from biostat_audit.inputs import read_local
from biostat_audit.patch import LIMIT, parse
from biostat_audit.policy import load_policy_bytes
from biostat_audit.reporting import write_new
from biostat_audit.repository import committed_blob, diff_commits, policy_blob
from biostat_audit.verification import (digest, directory, discrepancies, encoded, matches,
                                        plan, read_receipt, require, save)
from biostat_audit.verify import primary_diff
from . import VERSION
from .purchasing import reconcile
from .erp import day, PROFILES
from .analytics import analyze, exports, csv_export
from .dual import compare_reviews
from .management import management
from .tables import LAYOUT, TableError, load_tables
from .matching import ledger, reconcile_tables
from .worklist import (MAX_NOTES, ReviewLimit, blank, canonical, check_notes, code_pass, collect,
                       mark_documentation, page)


def options(argv):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--version", action="version", version="Harvey BioStat Review " + VERSION)
    sources = p.add_mutually_exclusive_group()
    sources.add_argument("--pilot", action="store_true", help="Dated purchasing and management demo")
    sources.add_argument("--sample", action="store_true", help="Synthetic three-way matching example")
    sources.add_argument("--demo", action="store_true", help="Built-in synthetic code and invoice lines")
    sources.add_argument("--repo", type=Path, help="Trusted repository root. Supply --base")
    sources.add_argument("--patch", type=Path, help="UTF-8 unified diff")
    p.add_argument("--base")
    p.add_argument("--head")
    p.add_argument("--preset", choices=["cdisc"])
    p.add_argument("--policy", help="Biostat policy path relative to the base tree, Git mode only")
    p.add_argument("--purchases", type=Path, help="One consolidated purchase row per invoice and PO line")
    p.add_argument("--decimal-comma", action="store_true", help="CSV/TSV only, use 12,34 without thousands separators")
    p.add_argument("--as-of", help="Export cutoff YYYY-MM-DD, required for dated exports")
    p.add_argument("--erp", choices=sorted(PROFILES), default="standard", help="Flattened export profile")
    p.add_argument("--workbook", type=Path, help="One .xlsx workbook with Orders, Receipts, Invoices")
    for role in LAYOUT:
        p.add_argument("--" + role, type=Path, help="Separate " + role + " export (.xlsx, .csv or .tsv)")
    p.epilog = "Use --pick alone for the desktop file chooser (requires Tk)."
    p.add_argument("--local-index", action="store_true", help="Write source file numbers and names to private stderr")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="New private directory outside the source repository")
    mode.add_argument("--check", type=Path, help="Rebuild and compare all evidence without modifying it")
    p.add_argument("--review-sha256", help="Independently retained digest of review.json for --check")
    p.add_argument("--answers", type=Path, help="Validate a separate notes file on --check")
    p.add_argument("--second-answers", type=Path, help="Independent second notes file, requires --answers")
    p.add_argument("--handoff", type=Path, help="New folder for verified dual review and management report")
    a = p.parse_args(argv)
    a.tables = {k: getattr(a, k) for k in (*LAYOUT, "workbook") if getattr(a, k)}
    if ((a.second_answers and not a.answers) or (a.handoff and not a.second_answers)
            or ((a.erp != "standard" or a.as_of is not None) and not a.tables)
            or (a.pilot and (a.purchases or a.tables or a.preset))
            or not (a.demo or a.sample or a.pilot or a.repo or a.patch or a.purchases or a.tables)
            or (a.decimal_comma and not any(v.suffix.lower() in (".csv", ".tsv") for v in a.tables.values()))
            or (a.tables and set(a.tables) not in ({"workbook"}, set(LAYOUT)))
            or (a.tables and (a.purchases or a.sample or a.demo))
            or ((a.demo or a.sample) and (a.purchases or a.preset))
            or (a.repo and (not a.base or a.head == "" or a.policy == ""))
            or (not a.repo and any(x is not None for x in (a.base, a.head, a.policy)))
            or (not a.repo and not a.patch and (a.preset or a.local_index))
            or (a.check and not a.review_sha256)
            or (not a.check and (a.review_sha256 is not None or a.answers))):
        p.error("Check input combination. Replay requires --check and --review-sha256 with the original inputs.")
    return a


def bounded(path, limit):
    data = read_local(path, limit, follow_links=False)
    require(0 < len(data) <= limit)
    return data


def execute(a):
    root = a.out or a.check
    evidence = root / "evidence"
    stage = "directory"
    try:
        if a.handoff:
            require(not a.handoff.exists() and not a.handoff.is_symlink())
            require(not a.handoff.resolve().is_relative_to(root.resolve()))
            if a.repo:
                require(not a.handoff.resolve().is_relative_to(a.repo.resolve()))
        if a.out:
            require(not root.exists() and not root.is_symlink())
            if a.repo:
                require(not root.resolve().is_relative_to(a.repo.resolve()))
        else:
            directory(root, {"review.json", "index.html", "notes.blank.json", "evidence", "matches.csv",
                             "suppliers.csv", "trends.csv", "delivery.csv", "costs.csv", "management.html"})
        stage = "purchases"
        orders = None
        order_sha = None
        source_info = {}
        analytics = None
        if a.tables or a.sample or a.pilot:
            stage = "import"
            cutoff = day("2026-12-31" if a.pilot else a.as_of or "")
            if a.as_of is not None and (not cutoff or cutoff.isoformat() != a.as_of):
                raise TableError("Use --as-of YYYY-MM-DD.")
            tables, source_info = load_tables(a.tables, demo=a.sample, decimal_comma=a.decimal_comma,
                                              profile=a.erp, pilot=a.pilot)
            stage = "match"
            orders = reconcile_tables(tables)
            stage = "analytics"
            analytics = analyze(tables, orders, cutoff)
            order_sha = digest(canonical(source_info))
        elif a.purchases or a.demo:
            data = (files("harvey_review").joinpath("purchases.csv").read_bytes() if a.demo
                    else bounded(a.purchases, 8_000_000))
            orders = reconcile(data)
            order_sha = digest(data)
        stage = "source"
        inputs, labels, policy = {}, {}, {}
        if a.repo:
            raw, pair = primary_diff(a.repo, a.base, a.head or "HEAD")
            inputs["primary"] = raw, pair
            inputs["whole"] = diff_commits(a.repo, pair["base_commit"], pair["head_commit"], whole_file=True)
            if a.policy:
                policy = load_policy_bytes(policy_blob(a.repo, pair["base_commit"], a.policy))
        elif a.patch or a.demo:
            raw = (files("harvey_review").joinpath("example.diff").read_bytes() if a.demo
                   else bounded(a.patch, LIMIT))
            inputs["primary"] = raw, None
        receipt, bundles, code = None, {}, {}
        if inputs:
            for h in parse(raw):
                require(labels.setdefault(h.label, h.file_id) == h.file_id)
            stage = "biostat"
            created = None
            if a.check:
                original, created = read_receipt(evidence, None)

            def blobs(label):
                return tuple(committed_blob(a.repo, pair[key], label) for key in ("base_commit", "head_commit"))

            receipt, bundles = plan(inputs, preset=a.preset, policy=policy, created=created,
                                    blob_reader=blobs if a.repo else None)
            stage = "code"
            for name, (patch, _) in inputs.items():
                code[name] = code_pass(patch, labels)
                require(code[name]["patch_sha256"] == receipt["passes"][name]["patch_sha256"])
            if "whole" in inputs:
                mark_documentation(inputs["whole"][0], code)
        stage = "tasks"
        tasks = collect(receipt, bundles, code, orders)
        report = dict(schema="harvey-review/3", version=VERSION, synthetic=a.demo or a.sample or a.pilot,
                      analytics=analytics, erp=a.erp,
                      sources=source_info, decimal_comma=a.decimal_comma,
                      scope=receipt["scope"] if receipt else "purchases_only",
                      biostat=receipt, code=code, purchase_sha256=order_sha, purchasing=orders,
                      tasks=tasks, attention_required=bool(tasks), reviewer_decision=None)
        content = encoded(report)
        pin = digest(content)
        form = blank(report, pin)
        output = {"review.json": content, "notes.blank.json": encoded(form), "index.html": page(report, pin)}
        if source_info:
            output["matches.csv"] = ledger(orders)
            output.update(exports(analytics, orders))
            output["management.html"] = management(report, pin)
        if a.out:
            stage = "write"
            root.mkdir(mode=0o700)
            if inputs:
                save(evidence, receipt, bundles)
            for name, data in output.items():
                write_new(root / name, data)
        else:
            stage = "replay"
            require(pin == a.review_sha256.lower())
            directory(root, set(output) | ({"evidence"} if inputs else set()))
            if inputs:
                require(original == encoded(receipt) and not discrepancies(evidence, receipt, bundles))
            require(all(matches(root / name, data) for name, data in output.items()))
        result = dict(operation="created" if a.out else "verified", review_sha256=pin,
                      task_count=len(tasks), attention_required=bool(tasks), reviewer_decision=None)
        if source_info:
            result["purchasing"] = {k: v for k, v in orders.items() if k != "groups"}
            result["delivery"] = analytics["delivery"]
        if a.answers:
            stage = "notes"
            answers = bounded(a.answers, MAX_NOTES)
            result.update(notes=check_notes(answers, form), notes_sha256=digest(answers))
            result["outstanding"] = result["notes"]["open"] + result["notes"]["follow_up"]
        if a.second_answers:
            stage = "dual_review"
            dual = compare_reviews(answers, bounded(a.second_answers, MAX_NOTES), form)
            result["dual"] = {k: v for k, v in dual.items() if k != "items"}
            result["outstanding"] = dual["outstanding"]
            if a.handoff:
                stage = "handoff"
                for task, row in zip(tasks, dual["items"], strict=True):
                    row["group"] = task.get("group_id", "")
                    row["engine"] = task["engine"]
                package = {"comparison.json": encoded(dual),
                           "decisions.csv": csv_export(dual["items"], ["task", "first", "second", "comparison", "group", "engine"]),
                           "management.html": management(report, pin, dual)}
                a.handoff.mkdir(mode=0o700)
                for name, data in package.items():
                    write_new(a.handoff / name, data)
                result["handoff_sha256"] = {name: digest(data) for name, data in package.items()}
        if a.local_index:
            print(json.dumps({i: label for label, i in labels.items()}, ensure_ascii=True), file=sys.stderr)
        return result, int(bool(tasks))
    except (TableError, ReviewLimit) as exc:
        return dict(operation="stopped", stage=stage, message=str(exc),
                    attention_required=True, reviewer_decision=None), 2
    except (OSError, ValueError, RuntimeError, OverflowError, TypeError, KeyError, IndexError,
            ImportError, csv.Error, subprocess.SubprocessError, AssertionError):
        return dict(operation="stopped", stage=stage, attention_required=True, reviewer_decision=None), 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--pick"]:
        from .picker import pick
        return pick(lambda args: execute(options(args)))
    result, rc = execute(options(argv))
    print(json.dumps(result, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
