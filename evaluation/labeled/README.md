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

Predictions use the same shape with `predicted` instead of `labels`, or
run `score.py --scan` to generate predictions from the patch files.

## Scoring

```bash
python3 -B -m evaluation.labeled.score evaluation/labeled/labels.jsonl --scan
```

Reports per-rule TP/FP/FN, precision, recall and the share of patches
requiring attention. Treat any number produced from the synthetic seed
file as a plumbing check, not a result.
