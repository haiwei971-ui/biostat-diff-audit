# Run the advisory GitHub Action

## Compare and replay two committed revisions

Use the [verification workflow](../examples/verify-workflow.yml) for a two-pass review. The template also checks the receipt digest and both review pages. Keep an independent copy of the receipt digest for later replay. The separate [verification Action](../verify/action.yml) uses the same checkout requirements as the original Action below. It pins the two commit IDs, compares function and whole-file context, then recomputes both scans against the stored receipt. It adds a summary of human tasks to the job. It never rebuilds disputed evidence in CI.

```yaml
      - name: Verify both contexts and replay the evidence
        id: evidence
        uses: haiwei971-ui/biostat-diff-audit/verify@938b0d4e0157a2678eb0af562229ab0883cea09f
        with:
          base: ${{ github.event.pull_request.base.sha }}
          head: HEAD
          preset: cdisc
          fail-on-attention: 'false'
```

Use the required `base`, optional `head` (default `HEAD`), optional `preset` (empty or `cdisc`), optional repository-relative `policy` JSON file, read from the base revision, and optional `sarif-paths` (default `'false'`). By default verified evidence with pending work produces a warning. Set `fail-on-attention: 'true'` to fail the step on any pending task. When `sarif-paths: 'true'` is set, `report-sarif` is written outside `review-dir` with repository-relative paths for GitHub Code Scanning while the sealed `review-dir` files remain path-redacted and replay-verifiable. A failed verification always fails the step. Neither mode approves a change.

| Output | Meaning |
| --- | --- |
| `attention-required` | Outstanding work from either scan, comparison or retry |
| `observations-match` | Agreement of ordered observations only, excluding separate caller checks |
| `caller-checks-match` | Agreement of the ordered unverified caller records |
| `observations-and-callers-match` | Raw agreement on both observations and caller tasks |
| `callers-restored` | Number of clipped R contexts confirmed by strict replay from the two pinned Git blobs |
| `match-after-caller-replay` | Agreement on ordered observations and remaining unverified callers. Use `attention-required` to route human work. |
| `receipt-sha256` | Verified receipt digest to retain separately |
| `review-dir` | Local job directory containing `REVIEW.md`, `REVIEW.html`, `receipt.json` and both report sets |
| `review-html` | Standalone offline HTML overview (`REVIEW.html`) inside `review-dir` |
| `report-sarif` | SARIF 2.1.0 path for primary findings (`primary/report.sarif` by default, or an external path-populated SARIF when `sarif-paths: 'true'`) |

A restored caller can produce `observations-and-callers-match=false` and `match-after-caller-replay=true` in the same run. The [CI example](../.github/workflows/checks.yml) exercises this case with a clipped test and an unrelated event change. Both the original reports and the private `primary/callers.json` remain available for inspection. Restored context still requires human review.

When either pass skips hunks, the summary lists counts by direction. Open `REVIEW.md` and the linked `gaps.json` in the private output to inspect lines and observation numbers. A visible context mismatch stops the step before it returns a verified directory.

Reports remain in the runner's temporary directory. Nothing is uploaded automatically. Retain the receipt and the original reports in a private controlled location if needed. This Action is for local Git pairs. See the [verification CLI](verification.md) for patch-only input or guarded recovery and the [verified CI run](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52243942332) for the synthetic example.

## Run a single advisory scan

The [composite action](../action.yml) uses Bash, Git and Python 3.10 or later. The static scanner has no third-party Python runtime dependencies. It requires no token of its own and makes no network requests. The example uses a read-only Ubuntu runner and pins both actions to commits. The checkout makes the two revisions available locally.

```yaml
name: Biostat QC
on:
  pull_request:
    branches: [main]
permissions:
  contents: read
jobs:
  review:
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          fetch-depth: 0
          persist-credentials: false
      - name: Review the proposed merge against its base
        id: qc
        uses: haiwei971-ui/biostat-diff-audit@938b0d4e0157a2678eb0af562229ab0883cea09f
        with:
          base: ${{ github.event.pull_request.base.sha }}
          head: HEAD
          preset: cdisc
```

A copy-pasteable pull-request workflow template with an optional SARIF upload step is provided at [examples/biostat-qc-workflow.yml](../examples/biostat-qc-workflow.yml).

On a pull request this example compares the base with the checked-out merge result. To review a different pair, supply both local commit IDs explicitly. The scanner compares the two endpoints directly. Ensure both are present. Git mode reads all tracked changes in the comparison. Unsupported or binary changes may require preparing a focused text patch.

For an existing UTF-8 unified diff within the checkout, replace the `with` block of the review step with the following input. Omit both revision inputs in this mode.

```yaml
        with:
          patch: review/changes.diff
          strict-context: 'true'
```

Use a trusted event or reviewed workflow for the job configuration. Use a pinned copy of the scanner when reviewing proposed code from another branch. Treat a contributor-supplied patch as an example unless its digest is independently tied to the intended commits. Avoid privileged triggers and never provide sensitive data, source logs or credentials as inputs. The scanner reads the patch as data and does not execute it.

For a broader second review, add `whole-file: 'true'` to the repository-mode inputs above. This option is available at the pinned development commit. It does not change the existing `v0.1.0` tag. Both endpoints must be available locally. The usual size limits apply.

The pinned Action uses `experimental-4` rules with `paired-14` recovery by default. See [upgrading policies](verification.md#reviewed-findings-and-waivers) before reusing a waiver. A `scope` note means the visible fragment parsed but the reviewer needs to identify an enclosing call or compare functions across hunks. The verified after-image option is available through the CLI. For repository comparisons the Action can request full files with `whole-file`. Check `boundary_recovery` in the JSON report for paired model assignments and confidence-level evidence. When `caller_verified` is false, inspect the omitted call, any `supporting_hunks` and the [manual QC task](holdout5-regression.md#manual-review-outside-the-observation-list) under `qc_check`. These checks remain visible in JSON, SARIF and Markdown even when the status is `no_signal` and `needs-context` is false. Look at `needs-context` even when every hunk parsed. Use the same two commit IDs for any whole-file follow-up.

## Inputs and outputs

| Input | Behavior |
| --- | --- |
| `patch` | Relative file inside the workspace. Path traversal and paths outside the workspace are rejected. |
| `expected-patch-sha256` | Optional 64-digit hex digest of the exact diff bytes from a trusted source. A mismatch fails before reports are written. |
| `base` | Local Git revision, required in repository mode. Choose exactly one of patch and base. |
| `head` | Optional target revision for repository mode. Defaults to HEAD. |
| `preset` | Empty for default behavior, or `cdisc`. |
| `policy` | Optional repository-relative path to a regular JSON file of at most 65,536 bytes. Both Actions use the exact resolved base commit for Git reviews. An absent file or symlink fails the step. Patch mode reads from a trusted workspace with a warning. |
| `whole-file` | Set to `'true'` for complete changed files with strict parsing. Requires `base`. Defaults to `'false'`. |
| `strict-context` | Set to `'true'` to turn off boundary recovery. Defaults to `'false'`. |
| `sarif-paths` | Set to `'true'` to populate repository-relative paths in `report-sarif` for GitHub Code Scanning. Defaults to `'false'` (redacted `file-<N>` URIs). |

| Output | Meaning |
| --- | --- |
| `status` | `review`, `needs_context` or `no_signal` |
| `needs-context` | Includes context requests even if the overall status is review |
| `unverified-callers` | Number of manual caller checks outside the observation list |
| `attention-required` | `true` if a finding, context request, incomplete hunk or manual caller check needs attention |
| `observation-count` | Number of all observations |
| `patch-sha256` | Digest of bytes actually scanned |
| `report-html` | Standalone review page with temporary checkboxes and print styles |
| `report-checksums` | Path to `SHA256SUMS` covering the four report files |
| `report-json` | Local JSON path available to later steps in the same job |
| `report-markdown` | Local Markdown QC checklist path for that job |
| `report-sarif` | Local SARIF 2.1.0 report path for optional GitHub Code Scanning upload |

The Action writes one private report directory under the runner temporary directory. To verify the four files on the same Ubuntu runner, add this step directly after the review step.

```yaml
      - name: Verify the local report set
        env:
          SUMS: ${{ steps.qc.outputs.report-checksums }}
        run: |
          cd "$(dirname "$SUMS")"
          sha256sum -c SHA256SUMS
```

Keep an independent copy of the manifest for later integrity checks. It cannot authenticate the submitter. Keep the reports away from blind reviewers.

The Action appends the checklist to the GitHub job summary. Large summaries over 900,000 UTF-8 bytes are replaced by a short notice. The full files remain on the runner for subsequent steps. Nothing is automatically uploaded as an artifact or posted to a pull request. Follow the repository's retention policy for reports.

A successful job means that a report was produced. Review findings and context requests leave the step successful. Invalid inputs, unsupported diff formats, inaccessible revisions and empty comparisons fail the step. Check `attention-required` before deciding whether to open the full checklist. The same Boolean appears in JSON as `attention_required` and in SARIF under `runs[0].properties.attention_required`. Markdown shows the flag above the coverage counts. A result with `status=no_signal` and `needs-context=false` may still have a positive `unverified-callers` count. The following optional step prints the counts and leaves the review decision to a person.

```yaml
      - name: Flag work for the reviewer
        if: steps.qc.outputs.attention-required == 'true'
        env:
          CALLERS: ${{ steps.qc.outputs.unverified-callers }}
          OBSERVATIONS: ${{ steps.qc.outputs.observation-count }}
        run: echo "Inspect the QC checklist ($OBSERVATIONS observations, $CALLERS caller checks)."
```

A false flag covers only the scanner's supported checks. It gives no authorization to approve a change.

The [smoke test](../.github/workflows/checks.yml) checks all eleven outputs against the survival example. It compares the JSON and SARIF digests, context counts, rules and locations and checks the Markdown checklist. It also verifies the report manifest and opens the synthetic HTML page in headless Chrome for a DOM and PDF smoke test. See the [verified run](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52243942332).

By default SARIF uses `file-<N>` placeholders. When paths are enabled, the scanner encodes URI characters and rejects absolute paths, parent traversal, backslashes and ambiguous path components. Fingerprints use the path digest so reordering files alone keeps a result stable.
