"""Compare full observation objects and retain manual checks outside the score."""
import argparse
from collections import Counter
from pathlib import Path

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from .external import HERE, decision, digest, external_inputs, read, reference


def verify(cache):
    path = HERE / "holdout5-results.json"
    if digest(path.read_bytes()) != "92169bd107ebcbad53d70ea965e9b50221d2b13fd21313427d7b1193c3d39752":
        raise ValueError("First score changed")
    archived = read(path)
    regression = reference(holdout5=True)
    counts = Counter()
    checks = {}
    for (case, expected, raw, full), prior, row in zip(
            external_inputs(cache, holdout5=True), archived, regression, strict=True):
        key = case["id"]
        whole = audit(full, preset="cdisc", strict_context=True)
        if (prior["id"] != key or prior["expanded"] != decision(whole)
                or prior["expanded_sha256"] != digest(full) or row["expanded"] != prior["expanded"]):
            raise ValueError("Frozen whole-file comparison changed for " + key)
        image = (cache / (case["sha"] + ".source")).read_bytes()
        for mode, extra in (("original", {}), ("assisted", dict(after_image=image, after_sha256=expected))):
            result = audit(raw, preset="cdisc", **extra)
            if (result["observations"] != whole["observations"] or decision(result) != row[mode]
                    or result["parsed_hunks"] != result["hunks"]):
                raise ValueError("Observation or coverage difference for " + key)
            counts[mode] += 1
            pending = [p for p in result["boundary_recovery"] if p.get("caller_verified") is False]
            previous = [(d["old_line"], d["new_line"]) for d in prior[mode]["decisions"]
                        if d["rule"] == "scope"]
            if previous != [(p.get("old_line"), p.get("new_line")) for p in pending]:
                raise ValueError("Caller check coordinates changed for " + key)
            if pending:
                md = markdown(result)
                properties = sarif(result)["runs"][0]["properties"]
                for item in pending:
                    if (item not in properties["boundary_recovery"] or not item.get("qc_check")
                            or item["qc_check"] not in md or "caller unverified" not in md):
                        raise ValueError("Missing manual check for " + key)
                    counts[mode+" QC"] += 1
                if mode == "original":
                    checks[key] = [p["hunk_index"] for p in pending]
    print("Complete observation objects compared", dict(counts))
    print("Patch-only manual caller checks by hunk", checks)
    return counts, checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    verify(parser.parse_args().cache)
