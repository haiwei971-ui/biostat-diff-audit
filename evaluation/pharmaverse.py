"""Replay pinned Pharmaverse (admiral and tern) excerpts and whole-file patches."""
import argparse
import csv
import difflib
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from biostat_audit import audit
from .coverage import expand
from .evaluate import HERE, make_patch, read


def extract_pharmaverse(case, data):
    """Extract a SHA-256-verified statement or contiguous hunk slice from a pinned commit."""
    if data["sha"] != case["sha"]:
        raise ValueError("Unexpected commit for " + case["id"])
    files = [f for f in data["files"] if f["filename"] == case["file"]]
    if len(files) != 1 or not files[0].get("patch"):
        raise ValueError("Missing source patch for " + case["id"])
    patch_text = files[0]["patch"]
    ext = Path(case["file"]).suffix[1:]

    if "slice" in case:
        start_anchor, end_anchor = case["slice"]
        lead_n = case.get("lead", 0)
        tail_n = case.get("tail", 0)
        raw = None
        for hunk in re.split(r"(?=^@@ )", patch_text, flags=re.M):
            if not hunk.startswith("@@ "):
                continue
            lines = [ln for ln in hunk.splitlines()[1:] if ln.startswith((" ", "+", "-"))]
            s_idx = next((i for i, ln in enumerate(lines) if start_anchor in ln[1:]), None)
            if s_idx is None:
                continue
            e_idx = next((j for j in range(s_idx, len(lines)) if end_anchor in lines[j][1:]), None)
            if e_idx is None:
                continue
            chunk = lines[max(0, s_idx - lead_n) : e_idx + 1 + tail_n]
            old = ["# extracted statement\n", *(ln[1:] + "\n" for ln in chunk if ln[0] in (" ", "-"))]
            new = ["# extracted statement\n", *(ln[1:] + "\n" for ln in chunk if ln[0] in (" ", "+"))]
            raw = "".join(difflib.unified_diff(
                old, new,
                fromfile=f"a/sample.{ext}", tofile=f"b/sample.{ext}",
                n=max(len(old), len(new)),
            )).encode()
            break
        if raw is None:
            raise ValueError("Missing slice for " + case["id"])
    else:
        def side(op, term):
            text = "# extracted statement\n"
            if term:
                for line in patch_text.splitlines():
                    if line.startswith(op) and not line.startswith(op * 3) and term in line:
                        return text + line[1:] + "\n"
                raise ValueError("Missing changed line for " + case["id"])
            return text

        raw = make_patch(ext, side("-", case["minus"]), side("+", case["plus"]), "sample")

    if hashlib.sha256(raw).hexdigest() != case["patch_sha256"]:
        raise ValueError("Excerpt digest mismatch for " + case["id"])
    return raw


def pharmaverse_cases(cache):
    for c in read(HERE / "pharmaverse.json"):
        raw = extract_pharmaverse(c, read(cache / (c["sha"] + ".json")))
        yield c, raw


def evaluate_pharmaverse(cases, scanner=None):
    scan = scanner or (lambda raw: audit(raw, preset="cdisc"))
    for c, raw in cases:
        expected = c["label"]
        rules = c["rules"]
        try:
            report = scan(raw)
            actual = report["status"]
            signals = [(o["rule"], o["status"]) for o in report["observations"]]
        except (ValueError, RecursionError, OverflowError):
            actual, signals = "error", []
        wanted = [] if expected == "no_signal" else [(r, expected) for r in rules]
        yield dict(
            id=c["id"],
            repo=c["repo"],
            sha=c["sha"],
            file=c["file"],
            rules=rules,
            expected=expected,
            actual=actual,
            patch_sha256=hashlib.sha256(raw).hexdigest(),
            signals=signals,
            exact=(actual == expected and signals == wanted),
        )


def summarize_pharmaverse(rows):
    def group_metrics(items):
        positives = [r for r in items if r["expected"] == "review"]
        negatives = [r for r in items if r["expected"] == "no_signal"]
        context = [r for r in items if r["expected"] == "needs_context"]
        tp = sum(all((rule, "review") in p["signals"] for rule in p["rules"]) for p in positives)
        fp = sum(any(s == "review" for _, s in n["signals"]) for n in negatives)
        fn = len(positives) - tp
        return dict(
            n=len(items),
            exact=sum(r["exact"] for r in items),
            tp=tp,
            fn=fn,
            fp=fp,
            positives=len(positives),
            controls=len(negatives),
            context=len(context),
            context_exact=sum(r["exact"] for r in context),
            errors=sum(r["actual"] == "error" for r in items),
        )

    all_rules = sorted({rule for r in rows for rule in r["rules"]})
    repos = sorted({r["repo"] for r in rows})
    return dict(
        total=group_metrics(rows),
        by_repo={repo: group_metrics([r for r in rows if r["repo"] == repo]) for repo in repos},
        by_rule={rule: group_metrics([r for r in rows if rule in r["rules"]]) for rule in all_rules},
    )


def inspect_cdisc(raw, strict=False):
    report = audit(raw, preset="cdisc", strict_context=strict)
    return dict(
        sha256=hashlib.sha256(raw).hexdigest(),
        hunks=report["hunks"],
        recovery=report["boundary_recovery"],
        **({"moved_tests": report["moved_tests"]} if "moved_tests" in report else {}),
        decisions=[{k: o[k] for k in ("rule", "status", "old_line", "new_line")}
                   for o in report["observations"]],
        parsed_hunks=report["parsed_hunks"],
        status=report["status"],
        needs_context=report["needs_context"],
        context_rules=[o["rule"] for o in report["observations"] if o["status"] == "needs_context"],
        signals=[o["rule"] for o in report["observations"] if o["status"] == "review"],
    )


def patch_inputs(cache):
    """Read only saved commit JSON. No after-image or Git checkout is required."""
    for c in read(HERE / "pharmaverse.json"):
        data = read(cache / (c["sha"] + ".json"))
        extract_pharmaverse(c, data)
        body = next(f["patch"] for f in data["files"] if f["filename"] == c["file"]).rstrip("\n")
        header = "--- a/" + c["file"] + "\n+++ b/" + c["file"] + "\n"
        yield c, header, body


def file_inputs(cache):
    """Return the same original and expanded inputs for both replay modes."""
    for c, header, body in patch_inputs(cache):
        raw_original = (header + body + "\n").encode()
        source = (cache / (c["sha"] + ".source")).read_bytes()
        full = expand(
            body.replace("\r\n", "\n").replace("\r", "").rstrip("\n"),
            source.decode("utf-8").replace("\r\n", "\n").replace("\r", ""),
        )
        raw_full = (header + full + "\n").encode()
        yield c, hashlib.sha256(source).hexdigest(), raw_original, raw_full


def original_result(case, raw, strict):
    report = inspect_cdisc(raw, strict)
    return dict(id=case["id"], repo=case["repo"], sha=case["sha"], file=case["file"],
                direct_parsed_hunks=(report["parsed_hunks"] if strict else
                                     audit(raw, preset="cdisc", strict_context=True)["parsed_hunks"]),
                original=report)


def coverage_pharmaverse(cache, strict=False, *, patch_only=False):
    if patch_only:
        for c, header, body in patch_inputs(cache):
            yield original_result(c, (header + body + "\n").encode(), strict)
        return
    for c, source_digest, raw_original, raw_full in file_inputs(cache):
        yield dict(**original_result(c, raw_original, strict), source_sha256=source_digest,
                   expanded=inspect_cdisc(raw_full, strict))


def agreement(rows):
    """Compare ordered reports without dropping context notes from the exact score."""
    def reviews(report):
        return [d for d in report["decisions"] if d["status"] == "review"]

    checks = {
        "status": lambda r: r["status"],
        "status and context flag": lambda r: (r["status"], r["needs_context"]),
        "review rules and lines": reviews,
        "all decisions and lines": lambda r: r["decisions"],
    }
    return {name: [row["id"] for row in rows if key(row["original"]) != key(row["expanded"])]
            for name, key in checks.items()}


def format_signals(row):
    return " ".join(f"{rule}/{kind}" for rule, kind in row["signals"]) or row["actual"]


def run_prior_stage(stage_dir, raw):
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "biostat_audit", "--preset", "cdisc", "--format", "json"],
        cwd=stage_dir, input=raw, capture_output=True, timeout=15, check=True,
    )
    return json.loads(proc.stdout)


def compare_with_stage(cache, stage_dir):
    cases = list(pharmaverse_cases(cache))
    prior_rows = list(evaluate_pharmaverse(cases, scanner=lambda raw: run_prior_stage(stage_dir, raw)))
    curr_rows = list(evaluate_pharmaverse(cases))
    for old, cur in zip(prior_rows, curr_rows):
        if old["id"] != cur["id"] or old["patch_sha256"] != cur["patch_sha256"]:
            raise ValueError("Mismatched comparison inputs")
        yield [
            cur["id"],
            cur["repo"],
            cur["sha"][:10],
            "+".join(cur["rules"]),
            cur["patch_sha256"],
            cur["expected"],
            format_signals(old),
            format_signals(cur),
            int(cur["exact"]),
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Directory with <sha>.json and <sha>.source files")
    parser.add_argument("--coverage", action="store_true", help="Output whole-file parser and context replay")
    parser.add_argument("--patch-only", action="store_true",
                        help="Replay original GitHub hunks using commit JSON alone")
    parser.add_argument("--strict-context", action="store_true", help="Disable paired boundary recovery in coverage mode")
    parser.add_argument("--check", action="store_true", help="Verify exact excerpt scores and saved coverage JSON")
    parser.add_argument("--compare", type=Path, metavar="STAGE_DIR",
                        help="Compare current scanner with an extracted stage checkout of an earlier revision")
    parser.add_argument("--details", action="store_true", help="Include per-case rows in summary JSON")
    args = parser.parse_args()

    if args.patch_only and (args.coverage or args.compare or args.details):
        parser.error("--patch-only is a standalone replay mode")
    if args.compare:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["id", "repo", "commit", "rules", "patch_sha256", "expected",
                         "experimental_2", "experimental_3", "exact"])
        writer.writerows(compare_with_stage(args.cache, args.compare))
        return 0

    if args.coverage or args.patch_only:
        if args.check and args.strict_context:
            parser.error("--check compares against default boundary-recovery coverage")
        cov = list(coverage_pharmaverse(args.cache, strict=args.strict_context, patch_only=args.patch_only))
        if args.check:
            expected = read(HERE / "pharmaverse-coverage.json")
            if args.patch_only:
                expected = [{k: v for k, v in row.items() if k not in ("expanded", "source_sha256")}
                            for row in expected]
            if not cov or cov != expected:
                raise SystemExit("Pharmaverse coverage differs from evaluation/pharmaverse-coverage.json")
            for mode in (("original",) if args.patch_only else ("original", "expanded")):
                reports = [row[mode] for row in cov]
                full = sum(r["parsed_hunks"] == r["hunks"] > 0 for r in reports)
                parsed = sum(r["parsed_hunks"] for r in reports)
                total = sum(r["hunks"] for r in reports)
                recovered = sum(len(r["recovery"]) for r in reports)
                direct_h = parsed - recovered
                context = sum(r["needs_context"] for r in reports)
                print(f"{mode}  {full}/{len(cov)} complete files, {parsed}/{total} hunks "
                      f"(direct {direct_h}/{total}), {recovered} recovered, {context} requesting context")
            if not args.patch_only:
                for name, differences in agreement(cov).items():
                    detail = " · differences " + ", ".join(differences) if differences else ""
                    print(f"{name}  {len(cov)-len(differences)}/{len(cov)} agree{detail}")
            return 0
        print(json.dumps(cov, indent=2))
        return 0

    rows = list(evaluate_pharmaverse(pharmaverse_cases(args.cache)))
    summary = summarize_pharmaverse(rows)
    if args.details:
        summary["cases"] = rows
    if args.check:
        if not all(r["exact"] for r in rows):
            raise SystemExit("Excerpt evaluation failed exact check")
        cov = list(coverage_pharmaverse(args.cache))
        if cov != read(HERE / "pharmaverse-coverage.json"):
            raise SystemExit("Pharmaverse coverage differs from evaluation/pharmaverse-coverage.json")
    print(json.dumps(summary, indent=2))
    return 0 if all(r["exact"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
