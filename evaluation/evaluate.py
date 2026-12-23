"""Replay labeled patches without executing the code in them. Offline by default."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path

from biostat_audit import audit

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent / "tests"
PYTHON = {"BSA-08", "BSA-12", "BSA-13", "BSA-15"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def make_patch(ext, old, new, stem="unit"):
    return "".join(difflib.unified_diff(
        old.splitlines(True), new.splitlines(True),
        fromfile=f"a/{stem}.{ext}", tofile=f"b/{stem}.{ext}",
    )).encode()


def synthetic():
    for case in read(TESTS / "design.json"):
        if case["label"] != "upstream_check":
            status = "no_signal" if case["label"] == "control" else case["label"]
            yield "design", case["id"], case["rule"], status, case["diff"].encode()
    # Challenge controls immediately follow the corresponding positive example.
    prior = None
    for i, (ext, old, new, rule, status) in enumerate(read(TESTS / "challenge.json"), 1):
        if not rule and (status != "no_signal" or not prior):
            raise ValueError("Unpaired control")
        yield "challenge", f"challenge-{i}", rule or prior, status, make_patch(ext, old+"\n", new+"\n")
        prior = rule if status == "review" else None
    for rule, cases in read(HERE / "phase2.json").items():
        for i, (status, old, new) in enumerate(cases, 1):
            ext = "py" if rule in PYTHON else "R"
            yield "phase2", f"{rule}-new-{i}", rule, status, make_patch(ext, old+"\n", new+"\n")


def survival():
    for rule, cases in read(HERE / "survival.json").items():
        for i, (status, old, new) in enumerate(cases, 1):
            yield "survival", f"{rule}-case-{i}", rule, status, make_patch("R", old+"\n", new+"\n")


def extract(case, data):
    """Select the first matching deleted and/or added line for one pinned commit."""
    if data["sha"] != case["sha"]:
        raise ValueError("Unexpected commit")
    files = [f for f in data["files"] if f["filename"] == case["file"]]
    if len(files) != 1 or not files[0].get("patch"):
        raise ValueError("Missing source patch for " + case["id"])

    def side(op, term):
        text = "# extracted statement\n"
        if term:
            for line in files[0]["patch"].splitlines():
                if line.startswith(op) and term in line:
                    return text + line[1:] + "\n"
            raise ValueError("Missing changed line for " + case["id"])
        return text

    raw = make_patch(Path(case["file"]).suffix[1:], side("-", case["minus"]),
                     side("+", case["plus"]), "sample")
    if hashlib.sha256(raw).hexdigest() != case["patch_sha256"]:
        raise ValueError("Excerpt mismatch for " + case["id"])
    return raw


def public(cache):
    for c in read(HERE / "public.json"):
        raw = extract(c, read(cache / (c["sha"] + ".json")))
        yield "public", c["id"], c["rule"], c["label"], raw


def evaluate(cases, scanner=audit):
    for suite, key, rule, expected, raw in cases:
        try:
            report = scanner(raw)
            actual = report["status"]
            signals = [(o["rule"], o["status"]) for o in report["observations"]]
        except (ValueError, RecursionError, OverflowError):
            actual, signals = "error", []
        wanted = [] if expected == "no_signal" else [(rule, expected)]
        yield dict(suite=suite, id=key, rule=rule, expected=expected, actual=actual,
                   patch_sha256=hashlib.sha256(raw).hexdigest(),
                   signals=signals, exact=actual == expected and signals == wanted)


def metrics(rows):
    # Recall uses all labeled positives. An abstention on a positive is a miss.
    positives = [r for r in rows if r["expected"] == "review"]
    negatives = [r for r in rows if r["expected"] == "no_signal"]
    context = [r for r in rows if r["expected"] == "needs_context"]
    tp = sum(any(k == p["rule"] and s == "review" for k, s in p["signals"]) for p in positives)
    fp = sum(any(s[1] == "review" for s in n["signals"]) for n in negatives)
    fn = len(positives) - tp
    return dict(n=len(rows), exact=sum(r["exact"] for r in rows), tp=tp, fn=fn, fp=fp,
                positives=len(positives), controls=len(negatives), context=len(context),
                context_exact=sum(r["exact"] for r in context),
                fnr=fn/len(positives) if positives else None,
                fpr=fp/len(negatives) if negatives else None,
                unresolved=sum(any(s[1] == "needs_context" for s in r["signals"]) for r in rows),
                coverage_requests=sum(any(s[0] == "coverage" for s in r["signals"]) for r in rows),
                errors=sum(r["actual"] == "error" for r in rows))


def summarize(rows):
    result = {"total": metrics(rows)}
    for name in ("suite", "rule"):
        result[name] = {k: metrics([r for r in rows if r[name] == k])
                        for k in sorted({r[name] for r in rows})}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Also replay pinned public excerpts from this directory")
    parser.add_argument("--details", action="store_true", help="Include per-case observations")
    args = parser.parse_args()
    inputs = {"synthetic": synthetic(), "survival": survival()}
    if args.cache:
        inputs["public"] = public(args.cache)
    output = {}
    ok = True
    for name, cases in inputs.items():
        rows = list(evaluate(cases))
        output[name] = summarize(rows)
        if args.details:
            output[name]["cases"] = rows
        ok = ok and all(r["exact"] for r in rows)
    print(json.dumps(output, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
