# 500 new R patches · first blind replay

**27 December 2026 · Experimental · Independent human review pending**

The original patch and strict whole-file scans gave the same ordered observations on **342/500** changes (68.4%). Both lists were empty on 311 changes. Among the 189 changes with any observation on either side, **31 matched** (16.4%). A quiet patch is weak evidence about whether a change needs review.

[Pre-scoring protocol](https://github.com/haiwei971-ui/biostat-diff-audit/blob/fb39d5cd4019d4a6f143ad2a18fd194d6ac5be4c/evaluation/holdout6.md) · [Locked sample and evaluator](https://github.com/haiwei971-ui/biostat-diff-audit/tree/b1c21a635d5f119ff088077f3dcb7a0af2a410ad/evaluation) · [Selection log](../evaluation/holdout6.md) · [Machine-readable aggregate](../evaluation/holdout6-summary.json)

## Design

Use 300 implementation patches and 200 test patches across 50 R projects. No repository name, selected commit or normalized patch digest overlaps the previous 480 changes from 53 projects. Each project contributes ten changes, with 363 distinct project/file pairs overall. The sample is purposive. Related commits and shared conventions are possible. These findings apply to this selection of public R code. Neither authorship by AI nor clinical use was a selection criterion.

The [scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/9a1ea57d84d56f20315125b7d844b5978fe90803) stayed unchanged throughout. All 500 patches stayed in the denominator. Each ran separately under `cdisc` as a short patch, with verified prefix assistance, and with strict whole-file input. The assisted run produced the same observations as the short patch on all 500 cases. Rebuilding both source blobs in an isolated Git repository reproduced **500/500 strict reports** on the recorded comparison fields. No upstream R code ran.

The original Git verification helper added a final newline to both sides. That erased the difference on three newline-only edits. The verifier now preserves the bytes until after Git computes the diff. The first predictions and aggregate were reproduced unchanged. The earlier [200-case result](holdout5-regression.md) followed development on those cases. It is a regression result.

## Coverage and agreement

| Endpoint | Count | Share |
| --- | ---: | ---: |
| Parsed short hunks | 834/1,046 | 79.7% |
| Fully parsed short patches | 357/500 | 71.4% |
| Fully parsed whole files | 500/500 | 100% |
| Same status and context flag | 350/500 | 70.0% |
| Same ordered review rules and locations | 493/500 | 98.6% |
| Same review list with a review on either side | 21/28 | 75.0% |
| Same ordered observations, including context requests | 342/500 | 68.4% |
| Same observations with any observation on either side | 31/189 | 16.4% |
| Same observations among fully parsed short patches | 342/357 | 95.8% |

Ordered observation tuples include rule, status and both line numbers. Comparing all observation fields, including wording and priority, gave the same 342 matches. A descriptive 95% project bootstrap interval for the overall proportion was **64.0% to 72.8%**. Draw 50 whole projects with replacement 5,000 times in first-appearance order with Python `random.Random(500).choices`. Use inclusive percentiles 2.5 and 97.5. This does not correct for purposive sampling.

Of 158 mismatches, 143 had unparsed hunks. The other 15 parsed completely, so fixing coverage alone will leave differences. All 143 incomplete reports requested more context. The patch-only run requested context on 168 files, including one with a review. The strict run did so on 20, including two with reviews.

| Patch status | Strict review | Strict context only | Strict no signal | Total |
| --- | ---: | ---: | ---: | ---: |
| Review | 21 | 0 | 1 | 22 |
| Context only | 6 | 18 | 143 | 167 |
| No signal | 0 | 0 | 311 | 311 |
| Total | 27 | 18 | 455 | 500 |

Of 45 strict review items, 31 appeared at the same locations on short input. Fourteen strict-only items occurred on six short patches that requested context. One further item appeared only on short input. Item counts retain duplicate occurrences. Neither side supplies an independent truth label. **Do not treat the six and one as confirmed errors.** A reviewer encountering a context request should inspect the full change before closing the review.

## Human evaluation remains open

No independent ballots have been received. **Miss rate and false-positive rate are unavailable.** Do not give this report, the key or predictions to reviewers. Two independent assignments cover all 500 diff bodies in separate random orders. They have no file headers or expected answers. Text can contain project clues. Use distinct reviewer codes, record time and rationale, then seek independent adjudication only for disagreements in decision or primary rule. Keep individual decisions and the case mapping outside the public repository.

The [locked rubric](../evaluation/holdout6.md) measures whether a patch warrants any in-scope QC review. It does not measure detection of every issue in a patch. Human uncertainties are reported and excluded from binary denominators. A model context-only decision counts as unflagged and is also reported separately. The [offline scorer](../evaluation/blind_labels.py) checks completeness and a label lock before comparing with the original prediction digest. It reports FN/(TP+FN), FP/(FP+TN), counts and project-level bootstrap intervals for each mode. Undefined denominators return null. Neither identity nor blinding can be verified by software.

## Reproduce privately

Use the [archived first-run checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/a2a6ec974dc43b85e66ee6a160b85322584c02a6) with a trusted Git installation, Python 3.10+, Bash, jq and authenticated GitHub CLI. The replay needs only the cache. The download below reads public metadata and both blobs. Keep the directory and detailed results away from reviewers. The public record commits to the full prediction file and stratified aggregates by digest while exposing only pooled counts. The [later regression](holdout6-regression.md) has a separate command and policy.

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
done < <(jq -r '.[] | [.repo, .sha, .parent, .file] | @tsv' evaluation/holdout6/*.json)
python3 -B -m evaluation.blind500 "$cache" --check --git \
  --private "$cache/first.json" > "$cache/aggregate.json"
```

The SHA-256 of the private first prediction file is `c37adc5b7d3cece23465674d6a231ef2377be3f7935f29621a2aac76234628f4`. The public summary also pins the canonicalized aggregate. A later fix must preserve both hashes and report its results as regression.
