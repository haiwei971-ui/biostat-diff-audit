# Evaluation and limits

The pilot uses synthetic code changes. It has no clinical validation, independent adjudication or measurement of real-world detection rates.

## Reproduction

From a trusted checkout, run `python3 -B -m unittest discover -v`. The fixture runner checks the exact rule and status, including the absence of extra observations. The design fixtures and a separate challenge set were [committed before the scanner](https://github.com/haiwei971-ui/biostat-diff-audit/commit/62b0d28b8971ba4ebfce7ce194d5ea5cbcdb94c9). Both sets were authored within this project and were visible to the implementer.

| Input | Expected review | Expected no signal | Expected context request | Scored |
| --- | ---: | ---: | ---: | ---: |
| Design cases for the eight pilot rules | 8 | 8 | 4 | 20 |
| Additional challenge cases | 8 | 8 | 4 | 20 |
| Total | 16 | 16 | 8 | 40 |

The full design file contains 37 patches. The 16 examples for future rules and the separate general assertion control are excluded from the pilot score. In the original design labels, control maps to no_signal. The challenge set covers multiline calls, changed parameter order, expanded subsets, similar directory names and unresolved values. Passing these checks only demonstrates agreement with the supplied examples.

The CLI suite also exercises malformed input, deleted fragments, partial context, policy settings, ignored comments, ambiguous pairing, multi-file reports and redaction. The [workflow](../.github/workflows/checks.yml) checks two R semantics examples separately. It uses only fixed synthetic inputs. It does not run code extracted from a patch.

## Baseline

The general [AI Diff Audit v1.7.0](https://github.com/haiwei971-ui/ai-diff-audit/tree/ff78660a1a12a25b718b601658b084ee09aac3bc) CLI ran on the 37 design patches with configuration disabled. None of the 36 domain examples produced general findings. The upstream positive control produced ASSERTION_WEAKENED. The comparison concerns hand-picked examples outside the primary scope of the general auditor.

To reproduce a single baseline result, set UPSTREAM to a trusted checkout of that revision.

```bash
python3 -IB "$UPSTREAM/scripts/audit-diff.py" --no-config --diff-file - --json --report-only < examples/missing.diff
python3 -B -m biostat_audit examples/missing.diff --format json
```

## Independent evaluation still needed

1. Obtain approval for a separate, de-identified corpus of changes. Keep whole projects separate from development fixtures. Reserve examples of justified changes and invalid input.
2. Have two statistical programmers label each change independently before seeing scanner output. Preserve disagreements and obtain a third decision where needed.
3. Freeze the scanner revision and trusted policy. Compare the same patches with the general auditor and the companion. Score each rule separately and document how each general finding maps to the review question.
4. Report raw true positives, false positives, false negatives, abstentions and execution failures. Measure reviewer time. Keep synthetic and real-world results separate and avoid percentages with empty denominators.
5. Keep exceptions tied to the affected change, reviewer, date and evidence. Any use as a gate needs a separate decision and evaluation.
