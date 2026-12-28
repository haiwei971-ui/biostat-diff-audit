# Run, verify and recover a review

Start with a trusted scanner checkout and Python 3.10 or newer. The installed equivalent of `python3 -B -m biostat_audit.verify` is `biostat-verify`. Keep generated evidence outside the source tree in a private, non-shared parent. Never give scanner output to blind reviewers.

## What runs automatically

| Priority | Previous manual step | Automatic check | Human boundary |
| --- | --- | --- | --- |
| 1 | Obtain more context and compare two reports | Pin both commits. Run function and whole-file scans even on quiet changes. Check file identities, edit positions, shared context, ordered observations and caller checks. | Inspect findings, coverage gaps, caller checks or differences from either pass. |
| 2 | Check results across formats | Derive pending work from the observations and recovery records. Check SARIF locations and statuses, the HTML queue count and checklist, then read back all files. | Decide if the statistical change is justified and record evidence separately. |
| 3 | Diagnose a broken delivery | Recompute from the same inputs. Locate missing or altered derivatives and optionally rebuild once into a new directory. | Investigate changed sources, policies, receipts and unexpected files. Preserve originals. |

These priorities reflect the order of repeated review work. No time savings have been measured.

## First run

```bash
python3 -B -m biostat_audit.verify examples/caller.diff --out ../qc-run-example
```

Expect **exit 1**. The example has no rule findings and one unresolved caller. The JSON on stdout has `evidence_verified=true` and `attention_required=true`. These flags answer different questions. Start at `../qc-run-example/REVIEW.md` or open `../qc-run-example/REVIEW.html` offline. Both link the per-pass offline reports and full checklists. A patch alone cannot establish whole-file agreement. The receipt says `patch_only` and `observations_match` is null.

To review two committed revisions in a trusted local analysis repository, run this from the scanner checkout.

```bash
python3 -B -m biostat_audit.verify --repo "$ANALYSIS_REPO" \
  --base "$BASE" --head "$HEAD_COMMIT" --preset cdisc --out ../qc-run-git
```

The first pass uses Git function context. The second uses strict whole-file context at the resolved commit IDs. Git sometimes repeats context lines across adjacent function hunks. Only for this overlap in a locally generated diff, the verifier requests a fresh three-line diff at the same IDs once. It records the discarded digest, checks the new edits against the whole-file diff and flags the retry for inspection. Supplied malformed patches never take this path. `--patch-sha256` applies to the exact primary bytes ultimately scanned.

Both passes use the same optional `--policy` JSON file and preset. Each pass keeps its own context-specific policy digest. A failed mandatory second pass stops verification. Ordinary `biostat-diff-audit` and the original advisory Action keep their existing scan modes and exit behavior.

## Interpret the handoff

A Git run compares both the changed lines and **every visible context line** at its normalized old and new position. A missing or split whole-file range, a misplaced insertion or a disagreement in shared text stops verification with `different_context`. This check covers parsed diff lines. The patch digest separately binds the raw bytes, including line endings.

| Receipt field | What it compares |
| --- | --- |
| `observations_match` | Ordered rule and context observations |
| `caller_checks_match` | Ordered recovery records marked `caller_verified=false`, including their locations |
| `observations_and_callers_match` | Both of the preceding comparisons |
| `attention_required` | Open work from either scan, including retries and incomplete coverage |

The three comparison fields are `null` for a patch alone. Even two identical lists may contain unresolved findings. Use `attention_required` and the process exit code to route the run.

### Restore a clipped R caller

For a Git pair with unverified callers, check the `caller_replay` section of the receipt and open `primary/callers.json` from `REVIEW.md`. Each record links a primary hunk to its original task. A restored record adds the actual line spans, structural categories, blob digests, context lengths and the strict scan's input and policy digests. The private checksum manifest covers these records. No source text, original filenames or call arguments are included.

1. The verifier reads the two pinned Git blobs without checking them out. It checks their normalized contents against the whole-file diff. A missing or mismatched blob stops verification with `caller_source`.
2. It looks for a complete enclosing function, call, test, literal or pipe continuation. The two sides must agree on their clipped structure and on every line added around the hunk. Another edit inside that padding disqualifies the window.
3. It replays the original edits at the same coordinates in strict mode. Restoration requires a complete parse with the same policy as the strict pass, no inferred boundaries, no unresolved callers and exactly the original hunk's ordered observations.
4. It compares remaining unverified caller records against the whole-file pass. A successful restoration changes the task to `review_restored_context`. Confirm the original QC question against both source ranges. In particular, inspect guard placement, arguments and test intent. A located call does not establish runtime behavior.

The raw receipt fields and the two original reports retain the first-pass comparison. `caller_replay.restored` and `caller_replay.remaining` count primary tasks. `caller_replay.observations_and_callers_match` combines the original observation comparison and the outstanding caller comparison after replay. Without a replay section use the original comparison. For a supplied patch the comparison remains unknown.

The search handles `r-shared-frame`, `r-test-transition`, `r-field-frame` and `r-literal-frame`. It examines at most 32 caller records with up to 512 extra lines per revision for each hunk, counting prefix and suffix together. Other methods, ambiguous scopes, incomplete scans, linked-hunk dependencies and unsupported syntax keep the task open and record a diagnostic `reason` (`unsupported_method`, `task_limit_exceeded`, `incomplete_pass_coverage`, `supporting_hunks_present`, `unsupported_language`, `missing_file_endpoint`, `source_unparseable`, or `window_or_replay_rejected`) on the `open` entry in `primary/callers.json`. The verifier never evaluates R or loads study data.

### Find an unparsed hunk

Each pass with missing coverage includes `gaps.json` in its checksum manifest. Each row contains a one-based file and hunk number for that pass, old and new ranges, and all linked one-based observation numbers. `REVIEW.md` shows up to 12 rows per pass and links the complete list. The receipt keeps only counts by direction. An unparsed hunk stays in the denominator. A parsed deletion can request review without producing a gap.

The endpoint check runs once per affected file. It scans R delimiters outside supported strings, quoted names and comments, or attempts a Python AST parse without evaluating the input. `base_only` or `head_only` identifies the revision where that check found an issue. `both` means each side showed an issue. `undetermined` includes inconclusive checks and balanced but unsupported expressions. `unsupported` calls for separate review. `patch_only` withholds attribution until both revisions are available.

For example, the observation can point to a changed line in a function signature while the endpoint check identifies the opening parenthesis several lines earlier. Inspect both locations. File-level evidence can be outside a specific hunk. Balanced R delimiters do not guarantee valid R syntax. Neither a direction nor an apparent repair closes the task.

### Reviewed findings and waivers

Start with a private copy of the exact diff and inspect every finding. In scanner JSON, a `review` row has a 64-character `fingerprint` derived from the repository path, rule, status, explanation and available before/after operands, values and source anchors. Testthat assertions, skips and R joins also use site coordinates. Moving these sites can prompt a fresh review. File order alone does not change a fingerprint. This identifier is separate from SARIF tracking.

```bash
python3 -B -m biostat_audit examples/missing.diff --format json
# Only after reviewing all visible findings, choose a new private file.
python3 -B -m biostat_audit examples/missing.diff --write-baseline ../accepted-v2.json
python3 -B -m biostat_audit examples/missing.diff --baseline ../accepted-v2.json --fail-on attention
```

The last example suppresses one occurrence. A new file, a changed field or an additional occurrence needs review. The scanner requires `biostat-baseline/2` with a `fingerprints` list, limited to 1 MiB. One entry covers one occurrence. Only visible review rows are written. A temporary waiver is never carried into a baseline. Read and write in separate runs. The two-pass verifier takes a trusted policy file and does not accept scanner baseline flags.

For temporary exceptions, use `--policy` with `waivers`. Each entry needs a `rule`, a nonempty `reason`, an ISO `expires` date and a `path` or `fingerprint`. Supplying both requires both to match. Prefer a fingerprint for a single finding. A path by itself covers all review findings of the rule at that path. Expiry is inclusive through the local calendar day. An expired waiver stops applying even during replay. If policy or effective approvals differ, preserve the original and create a separate run. Keep reasons free of sensitive text because the private JSON report includes them.

Bare lists, v1 baselines and 16-character waiver IDs cannot identify the reviewed change reliably. Re-scan without those exceptions, re-review and create fresh IDs. Keep the original evidence. Never pad or automatically convert old identifiers. Waivers and baselines cannot clear missing evidence or approve a change.

### Keep older receipts reproducible

Current `biostat-verification/2` receipts bind both `REVIEW.md` and `REVIEW.html` to their digests. A missing current HTML file counts as damage. A receipt predating `review_html_sha256` stops with `previous_verifier`. Keep all files and check the original with the trusted checkout that created it. A matching package version alone cannot identify a development checkout. Create a new run separately with `--out`. Recovery via `--repair-to` only rebuilds damaged files for matching receipts. Earlier v2 Git bundles with pending callers can also lack the replay file. If you see `previous_caller_format`, keep the original intact and use [the prior trusted revision](https://github.com/haiwei971-ui/biostat-diff-audit/commit/b122b685e74286e45c9d281cd4fa83b3d576808a) if it produced the receipt. Use a fresh output directory for a new comparison. A v1 receipt stops with `previous_schema`. Replay it using its original trusted verifier revision, such as [the earlier implementation](https://github.com/haiwei971-ui/biostat-diff-audit/commit/9db3924be667e776a9a9a50116dedf22ae44dcc1). For a new comparison, create a separate v2 directory and retain its digest independently. Keep both originals.

## Recompute and check

Retain the stdout `receipt_sha256` in an independent trusted record. Keep the tool revision, Git version, input and settings. For Git replay use the resolved commit IDs from the first run, even if a branch moves. Replace `--out` with `--check` and supply the retained digest.

```bash
python3 -B -m biostat_audit.verify examples/caller.diff \
  --check ../qc-run-example --receipt-sha256 "$SAVED_DIGEST"
```

Replay reuses the recorded UTC time and recomputes the other receipt fields and every expected file byte. The verifier never interprets paths from a saved checksum list. The on-disk layout consists of `receipt.json`, `REVIEW.md`, `REVIEW.html`, `primary/` and, for Git, `whole/`. Each pass contains JSON, Markdown, SARIF, HTML and `SHA256SUMS`. No source paths are rendered. A local check without a retained digest establishes reproducibility only. A digest alone cannot authenticate a reviewer or prove a clinical conclusion.

| Exit | Meaning | Next step |
| --- | --- | --- |
| 0 | Verified evidence, no pending flags within scope | Keep normal independent approval procedures. |
| 1 | Verified evidence with open human work | Read `REVIEW.md` and both checklists if present. A successful replay can return 1. |
| 2 | Verification stopped | Read `code` and `message`. Discard no evidence. Never use incomplete output for approval. |

An agent must also check `operation`, `evidence_verified`, scope and the expected digest. Missing output or an unexpected exit is an error. The receipt is written last. An interrupted directory without a verified receipt remains incomplete.

## Guarded recovery

For `code=damaged`, use the independently saved digest. New copies contain regenerated scanner output only. They cannot recover human notes.

```bash
python3 -B -m biostat_audit.verify examples/caller.diff \
  --check ../qc-run-example --receipt-sha256 "$SAVED_DIGEST" \
  --repair-to ../qc-run-rebuilt
```

If the check passes, no copy is made. Otherwise eligible derivative damage triggers one rebuild and byte-level readback. Confirm `operation=rebuilt` and repeat `--check` against the new copy with the same digest. The original directory stays unchanged. No recovery is allowed on receipt or input mismatch, unexpected entries, symlinks or special files. A regular macOS `.DS_Store` is ignored. Use an existing private parent under your control. Never modify the evidence tree concurrently.

## Scope

The verifier never executes the reviewed code, changes source files, fetches remote history, submits votes, approves changes or publishes reports. The two scans use the same engine. Matching outputs measure consistency across contexts. Independent human review remains necessary for accuracy estimates.

See the [repository procedure](../.agents/skills/biostat-qc/SKILL.md) and [GitHub Action instructions](github-action.md).
