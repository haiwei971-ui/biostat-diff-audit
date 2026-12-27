# 1,000 new R patches · first blind replay

**27 December 2026 · Paired 11 · Experimental · Independent human labels pending**

On **800/1,000** changes the original patch and strict whole-file scans produced identical ordered observations. Both lists were empty in 757 cases. Among the **243** changes where either input produced an observation, **43 matched (17.7%)**. Supplying a verified after-image improved exact agreement by one patch.

[Protocol before selection](https://github.com/haiwei971-ui/biostat-diff-audit/blob/2d1dbfb0ad716e6c8ed2077f893621083bef9f68/evaluation/holdout7.md) · [Locked sample and evaluator](https://github.com/haiwei971-ui/biostat-diff-audit/tree/811a32a8eaaa9abc3c42f5803074ab875271186f/evaluation) · [Selection ledger](../evaluation/holdout7-selection.tsv) · [Aggregate and digests](../evaluation/holdout7-summary.json) · [Human scoring](../evaluation/human1000.py)

## Design

The [frozen scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/fb34720f87f86008645a911c044790b54d43e36c) used the `cdisc` preset. Selection took six implementation and four test changes from each of 100 public R repositories absent from the previous 980 cases. All 1,000 commits and normalized patch bodies are distinct. The sample contains 702 project/file pairs. The [selection record](../evaluation/holdout7.md) describes exclusions and verification. The scanner source digest and policy were checked before scoring. No upstream code ran.

Each change ran with its original GitHub patch, the patch plus a verified after-image for bounded lookbehind, and the same edits expanded to full source in strict mode. No failures or context-only reports were dropped. A second run produced the same predictions and aggregate. Rebuilding Git pairs from original bytes reproduced all 1,000 strict results on the captured fields. Four of these strict reports were incomplete. Reproducing an incomplete report does not make it complete.

## Results

| Comparison to strict whole-file input | Original patch | Assisted patch |
| --- | ---: | ---: |
| Short hunks parsed | 1,526/1,765 | 1,526/1,765 |
| Patches with all hunks parsed | 833/1,000 | 833/1,000 |
| Same status | 815/1,000 | 816/1,000 |
| Same status and context flag | 813/1,000 | 814/1,000 |
| Same ordered review rules and line numbers | 992/1,000 | 992/1,000 |
| Same ordered review list when either has a review | 24/32 | 24/32 |
| Same ordered rule, decision and line tuples | 801/1,000 | 802/1,000 |
| Identical ordered observations, all fields | **800/1,000** | **801/1,000** |
| Identical observations when either list has entries | 43/243 | 43/242 |
| Identical observations and outstanding caller work | 799/1,000 | 800/1,000 |
| Same two lists among cases with observations or checks | 43/244 | 43/243 |

Full equality includes priority, wording, question, file index and both line numbers. One pair has equal decision tuples but different wording. For the caller comparison, include all `boundary_recovery` entries with `caller_verified: false`. Both short modes have one quiet patch with a pending task.

### Where the inputs disagree

Of the 200 original-patch differences, **167** contain at least one unparsed short hunk. Together they account for all **239** uncovered hunks. The remaining 33 have complete short parsing. In 32 both sides parse completely. In one the strict input is incomplete. Three other strict failures overlap incomplete short reports.

| Original patch status | Strict review | Strict context only | Strict quiet | Total |
| --- | ---: | ---: | ---: | ---: |
| Review | 26 | 2 | 0 | 28 |
| Context only | 4 | 32 | 176 | 212 |
| Quiet | 0 | 3 | 757 | 760 |
| Total | 30 | 37 | 933 | 1,000 |

A status can conceal a difference in which items were flagged. **Eight patches from seven projects** have different review lists. In six patches strict input has 15 additional review items. All six have incomplete short parsing. Four requested context only and two already had another review. In two further patches the short input produced three additional items while the strict scan requested context. Across the sample 32 review items matched one-to-one at the same rule and lines, with multiplicity preserved. Short input produced 35 items and strict input produced 47. The labels “short only” and “strict only” describe paired differences. Their correctness is unresolved.

### Uncertainty and limits

| Original-patch endpoint | Estimate | Descriptive 95% project bootstrap interval |
| --- | ---: | ---: |
| Hunk coverage | 86.5% | 82.5–89.6% |
| Exact observation agreement | 80.0% | 76.9–82.9% |
| Exact observation agreement among active cases | 17.7% | 12.9–23.0% |
| Agreement including pending caller checks | 79.9% | 76.8–82.9% |

Sample 100 projects with replacement 5,000 times, using `random.Random(1000)`, preserving the ten changes within each draw. Use pooled numerators and denominators and the inclusive 2.5th and 97.5th percentiles. All 5,000 draws were informative. Projects can share maintainers or conventions. Resampling does not remove purposive selection bias.

The [previous 500-patch regression](holdout6-recovery.md) used cases seen during development. This first score measures sensitivity on unseen projects. The two scans share logic and can share errors. The sample establishes neither clinical deployment nor AI authorship. These results cannot establish detection accuracy, effectiveness in practice or regulatory compliance.

## Human endpoint

No independent ballots were available when this report was prepared. **Precision, recall, F1, miss rate and false-positive rate are unavailable.** The [protocol](../evaluation/holdout7.md#human-endpoint) calls for two independent judgments per patch and independent adjudication of decision or primary-rule disagreements. Exclude unresolved human judgments and report the exclusions. A scanner context-only result counts as unflagged. Do not share this report, the mapping, repository links or predictions with reviewers. Only anonymized assignments belong in their review packets. The scorer validates coverage and label locks. Human identity, independence and blindness require external confirmation.

## Private reproduction

Use the checkout containing this report, a trusted Git installation, Python 3.10+, Bash, jq and authenticated GitHub CLI with sufficient API capacity. Keep outputs outside the repository and away from reviewers. The replay verifies both raw blob identifiers and SHA-256 digests and checks the original GitHub patch and both normalized endpoints. The public aggregate binds the private predictions and full stratified aggregate by digest.

```bash
set -euo pipefail
umask 077
cache="$(mktemp -d)"
while IFS=$'\t' read -r repo sha parent file
do
  gh api "repos/$repo/commits/$sha" > "$cache/$sha.json"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$sha" > "$cache/$sha.source"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$parent" > "$cache/$sha.before"
done < <(jq -r '.[] | [.repo, .sha, .parent, .file] | @tsv' evaluation/holdout7/*.json)
python3 -B -m evaluation.blind1000 "$cache" --check --git \
  --private "$cache/first.json" > "$cache/aggregate.json"
```

The source lock is intentional. If the scanner later changes, use the original report checkout. Keep all subsequent development results separate from this record.
