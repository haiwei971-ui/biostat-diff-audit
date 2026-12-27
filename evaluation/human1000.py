"""Lock independent ballots before opening the private first predictions."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
from statistics import quantiles

from .blind1000 import HERE, LOCK, MODES, digest, encoded, manifest, read

ASSIGNMENTS = "84f350a3761dc0d5672c374b683d37b6b98ae3f5446f76876d5be7b1b6e873d1"
R_RULES = {f"BSA-{n:02d}" for n in range(1, 20) if n not in {4, 6, 8, 15}}
LABELS = {"review", "no_signal", "needs_context"}


def validate_key(key, cases):
    if digest(encoded(key)) != ASSIGNMENTS or key["manifest"] != LOCK:
        raise ValueError("Unexpected assignment key")
    expected = Counter(c["patch_sha256"] for c in cases)
    seen = set()
    for role in "ABC":
        if Counter(key[role].values()) != expected or seen.intersection(key[role]):
            raise ValueError("Invalid assignment")
        seen.update(key[role])


def ballot(data, role, key, expected):
    if data["role"] != role or data["manifest"] != LOCK or data["complete"] is not True:
        raise ValueError("Expected the completed ballot for this round and role")
    labels = {}
    for d in data["decisions"]:
        patch = key[role].get(d["token"])
        label, rule = d["label"], d["rule"]
        if patch not in expected or patch in labels:
            raise ValueError("Unexpected or duplicate token")
        if label not in LABELS or (rule not in R_RULES if label == "review" else rule != ""):
            raise ValueError("Invalid decision or primary R rule")
        if not isinstance(d["reason"], str) or not d["reason"].strip():
            raise ValueError("Rationale required")
        if type(d["seconds"]) is not int or d["seconds"] < 1:
            raise ValueError("Record positive whole seconds")
        labels[patch] = (label, rule)
    if labels.keys() != expected:
        raise ValueError("Incomplete review or wrong dispute set")
    return labels


def reconcile(key, first, second, third=None):
    records = [first, second] + ([] if third is None else [third])
    people = [r["reviewer"] for r in records]
    if (any(not isinstance(p, str) or not p.strip() for p in people)
            or len({p.strip().casefold() for p in people}) != len(people)):
        raise ValueError("Independent reviewer codes required")
    expected = set(key["A"].values())
    a = ballot(first, "A", key, expected)
    b = ballot(second, "B", key, expected)
    disputed = {k for k in a if a[k] != b[k]}
    stats = dict(initial_label_matches=sum(a[k][0] == b[k][0] for k in a),
                 initial_exact_matches=len(a) - len(disputed), disputed=len(disputed),
                 seconds=[sum(d["seconds"] for d in r["decisions"]) for r in records])
    if disputed and third is None:
        return stats, None, [t for t, k in key["C"].items() if k in disputed]
    if third is not None:
        if not disputed:
            raise ValueError("No adjudication required")
        a.update(ballot(third, "C", key, disputed))
    stats["label_lock"] = digest(encoded([ASSIGNMENTS, *records]))
    stats["human_counts"] = dict(Counter(v[0] for v in a.values()))
    return stats, a, []


def rates(counts):
    tp, fp, fn, tn = [counts[k] for k in ("TP", "FP", "FN", "TN")]

    def ratio(n, d):
        return n/d if d else None
    return dict(precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                f1=ratio(2*tp, 2*tp+fp+fn), fnr=ratio(fn, tp+fn), fpr=ratio(fp, fp+tn))


def measure(rows, draws=5000):
    """Project-cluster percentile intervals. Count uninformative draws explicitly."""
    projects = defaultdict(Counter)
    counts = Counter(dict.fromkeys(("TP", "TN", "FP", "FN", "excluded", "context_only",
                                    "context_on_positive", "pending_files", "pending_checks"), 0))
    for project, label, predicted, pending in rows:
        if label not in LABELS or predicted not in LABELS:
            raise ValueError("Unknown status")
        bucket = projects[project]
        if label == "needs_context":
            bucket["excluded"] += 1
            continue
        positive = label == "review"
        flagged = predicted == "review"
        bucket[("T" if flagged == positive else "F") + ("P" if flagged else "N")] += 1
        bucket["pending_files"] += int(bool(pending))
        bucket["pending_checks"] += pending
        if predicted == "needs_context":
            bucket["context_only"] += 1
            bucket["context_on_positive"] += int(positive)
    for bucket in projects.values():
        counts.update(bucket)
    rng = random.Random(1000)
    groups = list(projects.values())
    resampled = {name: [] for name in rates(counts)}
    for _ in range(draws):
        sample = Counter()
        for group in rng.choices(groups, k=len(groups)):
            sample.update(group)
        for metric, value in rates(sample).items():
            if value is not None:
                resampled[metric].append(value)
    intervals = {}
    for metric, values in resampled.items():
        bounds = None
        if len(values) >= 2:
            cuts = quantiles(values, n=40, method="inclusive")
            bounds = [cuts[0], cuts[-1]]
        intervals[metric] = dict(percentile95=bounds, valid=len(values), draws=draws)
    return dict(counts=dict(counts), rates=rates(counts), cluster_bootstrap=intervals)


def score(cases, labels, predictions):
    if digest(encoded(predictions)) != read(HERE / "holdout7-summary.json")["first_sha256"]:
        raise ValueError("Expected the sealed first predictions")
    if [r["patch"] for r in predictions] != [c["patch_sha256"] for c in cases]:
        raise ValueError("Wrong prediction order")
    return {m: measure((case["repo"], labels[row["patch"]][0], row[m]["status"], row[m]["caller_checks"])
                       for case, row in zip(cases, predictions, strict=True)) for m in MODES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("key", "first", "second"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--third", type=Path)
    parser.add_argument("--disputes", type=Path, help="Create a private list of C tokens only")
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--lock")
    args = parser.parse_args()
    key, cases = read(args.key), manifest()
    validate_key(key, cases)
    stats, labels, tokens = reconcile(key, read(args.first), read(args.second),
                                      read(args.third) if args.third else None)
    if tokens:
        if args.disputes:
            with args.disputes.open("x", encoding="utf-8") as stream:
                json.dump(dict(manifest=LOCK, tokens=tokens), stream)
        raise SystemExit(f"Adjudicate exactly {len(tokens)} cases before scoring")
    if args.predictions or args.lock:
        if not args.predictions or args.lock != stats["label_lock"]:
            raise SystemExit("Supply sealed predictions and the exact label lock")
        stats["metrics"] = score(cases, labels, read(args.predictions))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
