# Human-labeled benchmark

Status: **format and scoring script landed; real human labels are pending.**
Nothing in this directory is yet a precision/recall claim. The replay
numbers elsewhere in this repository measure agreement with the scanner's
own whole-file scan, not accuracy against human judgment.

## Layout

- `labels.jsonl` — one JSON object per labeled patch (see schema below).
  The committed file contains synthetic examples only, marked
  `"synthetic": true`, so the scoring script can be exercised in CI.
- `score.py` — computes per-rule precision/recall and the attention rate
  from labels plus scanner predictions.

## Labeling protocol

1. Sample patches the scanner was **not** developed against; freeze the
   sample before labeling and never tune rules on it afterwards.
2. Two independent labelers with biostatistics QC experience label each
   patch blind to scanner output; disagreements are adjudicated by a
   third reviewer and recorded.
3. Label at rule granularity: for each BSA rule, `review` (a human should
   look), `quiet` (no signal), or `context` (cannot tell from the patch).
4. Record provenance: source repository, commit pair, labeler IDs,
   adjudication outcome. No participant data or proprietary code.

## Schema (one JSON object per line)

```json
{"id": "case-001", "synthetic": true,
 "patch": "examples/missing.diff",
 "labels": {"BSA-06": "review"},
 "labelers": ["synthetic"], "adjudicated": true}
```

Without `--scan` put a `predicted` map alongside `labels` in the same row. Use an explicit empty map for a quiet prediction. An optional boolean `attention_required` carries outstanding work such as a clipped caller. With `--scan` each patch path must be a regular file under the repository root. Use a private checkout for sensitive reviews. Duplicate keys, duplicate case IDs, unknown rules and unrecognized statuses stop scoring. Real rows require `adjudicated: true`.

## Scoring

```bash
python3 -B -m evaluation.labeled.score evaluation/labeled/labels.jsonl --scan
```

For each rule and patch, a `review` finding takes precedence over `context` regardless of observation order. A missing prediction for one rule counts as quiet. Only explicit human `review` and `quiet` labels enter the confusion matrix. Human `context` and missing labels are reported as `indeterminate` and `unlabelled`, respectively. A predicted context request does not satisfy a gold review. Precision and recall are null for empty denominators.

The attention rate counts patches with a non-quiet prediction or an explicit attention flag. The synthetic seed exercises the scoring code only. Keep synthetic and human datasets separate.
