# Run, verify and recover a review

Start with a trusted scanner checkout and Python 3.10 or newer. The installed equivalent of `python3 -B -m biostat_audit.verify` is `biostat-verify`. Keep generated evidence outside the source tree in a private, non-shared parent. Never give scanner output to blind reviewers.

## What runs automatically

| Priority | Previous manual step | Automatic check | Human boundary |
| --- | --- | --- | --- |
| 1 | Obtain more context and compare two reports | Pin both commits. Run function and whole-file scans even on quiet changes. Check file identities, changed text, line coordinates and ordered observations. | Inspect findings, coverage gaps, caller checks or differences from either pass. |
| 2 | Check results across formats | Derive pending work from the observations and recovery records. Check SARIF locations and statuses, the HTML queue count and checklist, then read back all files. | Decide if the statistical change is justified and record evidence separately. |
| 3 | Diagnose a broken delivery | Recompute from the same inputs. Locate missing or altered derivatives and optionally rebuild once into a new directory. | Investigate changed sources, policies, receipts and unexpected files. Preserve originals. |

These priorities reflect the order of repeated review work. No time savings have been measured.

## First run

```bash
python3 -B -m biostat_audit.verify examples/caller.diff --out ../qc-run-example
```

Expect **exit 1**. The example has no rule findings and one unresolved caller. The JSON on stdout has `evidence_verified=true` and `attention_required=true`. These flags answer different questions. Start at `../qc-run-example/REVIEW.md`. It links the offline report and full checklist. A patch alone cannot establish whole-file agreement. The receipt says `patch_only` and `observations_match` is null.

To review two committed revisions in a trusted local analysis repository, run this from the scanner checkout.

```bash
python3 -B -m biostat_audit.verify --repo "$ANALYSIS_REPO" \
  --base "$BASE" --head "$HEAD_COMMIT" --preset cdisc --out ../qc-run-git
```

The first pass uses Git function context. The second uses strict whole-file context at the resolved commit IDs. Git sometimes repeats context lines across adjacent function hunks. Only for this overlap in a locally generated diff, the verifier requests a fresh three-line diff at the same IDs once. It records the discarded digest, checks the new edits against the whole-file diff and flags the retry for inspection. Supplied malformed patches never take this path. `--patch-sha256` applies to the exact primary bytes ultimately scanned.

Both passes use the same optional `--policy` JSON file and preset. Each pass keeps its own context-specific policy digest. A failed mandatory second pass stops verification. Ordinary `biostat-diff-audit` and the original advisory Action keep their existing scan modes and exit behavior.

## Recompute and check

Retain the stdout `receipt_sha256` in an independent trusted record. Keep the tool revision, Git version, input and settings. For Git replay use the resolved commit IDs from the first run, even if a branch moves. Replace `--out` with `--check` and supply the retained digest.

```bash
python3 -B -m biostat_audit.verify examples/caller.diff \
  --check ../qc-run-example --receipt-sha256 "$SAVED_DIGEST"
```

Replay reuses the recorded UTC time and recomputes the other receipt fields and every expected file byte. The verifier never interprets paths from a saved checksum list. The on-disk layout consists of `receipt.json`, `REVIEW.md`, `primary/` and, for Git, `whole/`. Each pass contains JSON, Markdown, SARIF, HTML and `SHA256SUMS`. No source paths are rendered. A local check without a retained digest establishes reproducibility only. A digest alone cannot authenticate a reviewer or prove a clinical conclusion.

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
