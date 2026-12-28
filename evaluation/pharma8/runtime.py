"""Pair fixed R calls with their own deparsed diffs. No upstream code is read."""
import difflib
import json
from pathlib import Path
import subprocess

from biostat_audit import audit
from .guard import check, require


def run():
    check()
    script = Path(__file__).with_suffix(".R")
    result = subprocess.run(["Rscript", "--vanilla", str(script)], check=True,
                            stdout=subprocess.PIPE, text=True, timeout=120)
    versions, pairs = {}, {}
    for line in result.stdout.splitlines():
        cols = line.rstrip("\t").split("\t")
        if cols[0] == "VERSION":
            versions[cols[1]] = cols[2]
            continue
        kind, name, rule, expected_effect, effect, flag, before, after = cols
        require(kind == "PAIR" and name not in pairs and before != after, "Invalid R fixture")
        require(all(v in ("TRUE", "FALSE") for v in (expected_effect, effect, flag)), "Invalid outcome")
        raw = "".join(difflib.unified_diff([before + "\n"], [after + "\n"],
                                           "a/runtime.R", "b/runtime.R")).encode()
        report = audit(raw, preset="cdisc", strict_context=True)
        statuses = [o["status"] for o in report["observations"] if o["rule"] == rule]
        status = "review" if "review" in statuses else "context" if statuses else "quiet"
        target = "review" if flag == "TRUE" else "quiet"
        pairs[name] = dict(rule=rule, changed=effect == "TRUE", effect_expected=expected_effect == effect,
                           expected=target, actual=status, parsed=report["parsed_hunks"] == 1,
                           finding_codes=[o["rule"] for o in report["observations"]])
        print("R_PAIR", name, json.dumps(pairs[name], sort_keys=True))
    require(len(pairs) == 23 and set(versions) == {"R", "testthat", "dplyr", "survival"},
            "Missing R cases or packages")
    summary = dict(versions=versions, cases=len(pairs),
                   effect_checks=sum(v["effect_expected"] for v in pairs.values()),
                   parsed=sum(v["parsed"] for v in pairs.values()),
                   rule_matches=sum(v["actual"] == v["expected"] for v in pairs.values()),
                   differences=[k for k, v in pairs.items() if v["actual"] != v["expected"]])
    print("R_RUNTIME", json.dumps(summary, sort_keys=True))
    require(summary["effect_checks"] == len(pairs), "Investigate changes in R semantics")
    # Descriptive comparison with the preregistered scanner. Mismatches remain visible.
    if summary["differences"] or summary["parsed"] != len(pairs):
        print("::warning::Frozen scanner diverged from synthetic controls. Inspect R_RUNTIME.")


if __name__ == "__main__":
    run()
