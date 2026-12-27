"""Curated review prompts. No patch text or runtime values enter the checklist."""

TASKS = {
    "BSA-01": "List skipped tests and record a run in which each test executed.",
    "BSA-02": "Confirm the affected platforms and attach a replacement test run.",
    "BSA-03": "Reproduce values just inside and outside the tolerance with the pinned testthat edition.",
    "BSA-04": "Compare absolute and relative tolerances near zero and at the expected scale.",
    "BSA-05": "Reconcile missing and observed counts before and after each summary.",
    "BSA-06": "Compare excluded records and distinct units by group against the analysis plan.",
    "BSA-07": "Repeat the calculation using the recorded R seed and RNG settings.",
    "BSA-08": "Reproduce draws using the same NumPy version, generator family and seed.",
    "BSA-09": "Match the input snapshot and digest to the approved manifest.",
    "BSA-10": "Check storage permissions and confirm the write destination with its owner.",
    "BSA-11": "Reconcile the units entering and leaving each analysis set.",
    "BSA-12": "Compare unique units, row counts and missing identifiers in every denominator.",
    "BSA-13": "Compare duplicate keys, unmatched records and join multiplicity on both sides.",
    "BSA-14": "Test values on each boundary and verify the time unit and inclusivity.",
    "BSA-15": "Reconcile the original and filled values, including missing counts.",
    "BSA-16": "Verify the comparison family, adjustment method and number of tests.",
    "BSA-17": "Check the time origin, unit, start and stop boundaries and censoring type against the specification.",
    "BSA-18": "Reconcile events, censoring and missing statuses by group using the documented code mapping.",
    "BSA-19": "Compare the response, adjustment set, strata and interactions with the approved formula.",
    "scope": "Inspect the enclosing calls and function boundaries in both complete revisions.",
    "coverage": "Supply complete source context and repeat the comparison for the uncovered range.",
}


def checklist(report):
    rows = report["observations"]
    lines = ["", "## QC checklist", "", "**Pending human review**", "",
             "- [ ] Confirm the two revisions, analysis plan version, input digest and policy digest."]
    if report["recovered_hunks"]:
        lines.append("- [ ] Check all recovered boundaries against the original complete functions.")
    evidence = {item.get("evidence") for item in report.get("boundary_recovery", [])}
    if "repeated-test-guard" in evidence:
        lines.append("- [ ] Disambiguate repeated test titles and compare dependency guards in each test.")
    if "confidence-default" in evidence:
        lines.append("- [ ] Verify the confidence level, any overrides and the displayed interval labels.")
    if "paired-model-assignment" in evidence:
        lines.append("- [ ] Confirm the paired model assignments refer to the same analysis across functions.")
    if "verified-comparison-option" in evidence:
        lines.append("- [ ] Check whether the equality assertion should compare attributes such as class or units.")
    if "verified-function-boundaries" in evidence:
        lines.append("- [ ] Verify the responsibilities and callers of the changed functions.")
    if "verified-unchanged-join" in evidence:
        lines.append("- [ ] Compare the unchanged join with the added call. Confirm dynamic keys and multiplicity.")
    for item in report.get("boundary_recovery", []):
        if "qc_check" in item:
            lines.append(f"- [ ] Hunk {item['hunk_index']} · {item['qc_check']}")
    unverified = any(item.get("caller_verified") is False for item in report.get("boundary_recovery", []))
    if unverified:
        lines.append("- [ ] Inspect the omitted caller and intervening lines. Patch evidence is indirect.")
    if evidence & {"verified-case-branches", "patch-literal-mapping"}:
        lines.append("- [ ] Check category assignments, condition order and the fallback value.")
    if evidence & {"verified-forwarding", "patch-forwarding"}:
        lines.append("- [ ] Confirm the forwarded arguments and default values in the receiving function.")
    if evidence & {"verified-vector-gap", "patch-aligned-vectors"}:
        lines.append("- [ ] Check alignment and order of the literal vectors across both hunks.")
    if evidence & {"verified-snapshot-control", "patch-test-control"}:
        lines.append("- [ ] Review the control settings and the expected snapshot output.")
    if any(row["method"] == "r-test-setup" for row in report.get("boundary_recovery", [])):
        lines.append("- [ ] Inspect test setup scope, skip conditions and random seed placement.")
    if report.get("moved_tests"):
        lines.append("- [ ] Check fixture scope and execution order for moved tests.")
    groups = {(item["file_index"], tuple(item["ambiguous_model"]["old_lines"]), item["ambiguous_model"]["new_line"])
              for item in report.get("boundary_recovery", []) if "ambiguous_model" in item}
    for index, old, new in sorted(groups):
        prior = ", ".join(map(str, old))
        lines.append(f"- [ ] Inspect the split functions in file {index}. Compare old lines {prior} with new line {new}.")
    incomplete = report["parsed_hunks"] < report["hunks"]
    if incomplete:
        lines.append("- [ ] Resolve unparsed hunks before drawing a conclusion.")
    if report.get("comparison", {}).get("function_context") and (
            incomplete or unverified or groups or any(row["rule"] == "scope" for row in rows)):
        lines.append("- [ ] Retry these commits with `--whole-file` and compare the source lines.")
    if not rows:
        lines.append("- [ ] Check unsupported calls and omitted context even though no signal was reported.")
    for n, row in enumerate(rows, 1):
        line = row["new_line"]
        location = f"new line {line}" if line else f"old line {row['old_line'] or 'unknown'}"
        lines += [f"- [ ] **{n}. {row['rule']}** · {row['status']} · file {row['file_index']}, "
                  f"{location} · {TASKS[row['rule']]}",
                  "  - Evidence reference and rationale ____________________"]
    lines += ["- [ ] Record unresolved items and the independent reviewer’s disposition in the controlled record.",
              "", "**Reviewer** ____________________  **Date (UTC)** ____________________",
              "", "**Decision and follow-up reference** ____________________",
              "", "This checklist records review prompts only. It provides no automatic approval or electronic signature."]
    return lines
