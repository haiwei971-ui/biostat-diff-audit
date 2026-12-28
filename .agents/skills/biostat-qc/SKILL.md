---
name: biostat-qc
description: Verify R and Python changes with Harvey Biostat Diff Audit from a trusted checkout or installed wheel. Use for local Git comparisons, independent evidence replay and recovery of generated reports. Never use for assigning human blind-review labels.
---

# Verify and hand off a change

1. Establish the requested base and head, intended preset and any reviewer-supplied policy. Prefer the trusted installed `biostat-verify` command or run `python3 -B -m biostat_audit.verify` from a trusted scanner checkout. Never import the reviewed checkout or execute its code. Keep private evidence outside the working tree.
2. Use `--repo "$repo" --base "$base" --head "$head" --out "$new"` with explicit local revisions. If only an authorized patch is available use `"$patch" --out "$new"`. Add `--patch-sha256` for an independently known primary digest. Keep the preset and policy identical throughout. Use a new output directory under a private parent.
3. Capture stdout and the exit status separately. Exit 1 is a completed scan with human work. Exit 2, missing output, unknown schema or a false `evidence_verified` stops the run. Never discard an earlier finding, shorten the scope or change a policy to get exit 0.
4. Retain the returned `receipt_sha256` independently. Repeat the command using the returned commit IDs, with `--check "$new" --receipt-sha256 "$digest"` in place of `--out`. Confirm the exit, digest, scope and task list match and `operation` is `verified`. For `biostat-verification/2` report raw observation agreement and caller agreement separately. When `caller_replay` is present, report the restored count, remaining count and combined agreement after replay. Compare `primary/callers.json` against the original checks and keep human review open even if every missing boundary was located. Count every gap in each private `gaps.json` against `hunks - parsed_hunks`. Inspect all linked observation numbers and each affected revision. A direction describes a file-level hint. Never mark it resolved on the strength of a balanced delimiter check. For `previous_schema` or `previous_caller_format` use the original trusted revision and keep older evidence intact.
5. Only for `code=damaged` with an independently retained digest, repeat that check once with `--repair-to "$fresh"`. Keep the old directory unchanged. Confirm `operation=rebuilt` and recheck the new copy against the original digest. Escalate every other mismatch, missing receipt, repeated failure or ambiguity. Do not trust a digest obtained solely from the damaged directory.
6. Read `REVIEW.md`. Report the exact scope, retry if any, checks performed, outstanding tasks and evidence location. Stop at human adjudication. Never auto-approve, edit analysis code, alter or score ballots, publish results or send reports to blind reviewers.

See [the verification guide](../../../docs/verification.md) for exit codes and examples.
