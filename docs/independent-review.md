# Independent evaluation protocol

No independent reviewers have labeled the published cases. This workflow supports a new, separately authorized round. It runs locally. Keep private changes, label files and results out of this repository and public CI.

1. Set aside projects that were absent from development. Obtain authorization, remove identifiers and exclude sensitive data. Use a separate review coordinator. Pin the scanner commit and default policy before labeling. Record that revision, policy digest, case selection and reviewer assignments in a controlled location.
2. Use one target question per patch. Include justified edits, quiet controls and genuinely incomplete changes. Preserve the exact bytes as `<sha256>.diff`. Use separate files for other questions or record them for qualitative follow-up. The scorer accepts one decision per digest.
3. Give two reviewers the patches and target questions separately. Withhold scanner output, the other labels and any expected answers. Each reviewer records their own code, target rule, decision, time and a rationale. Document context and rationale separately from the scoring files.
4. Compare the labels. A different target rule also constitutes a disagreement. Give a third reviewer the disputed cases without tool results. Preserve the original records. Include exactly the disputed digests in the third file.
5. Run the scorer once the decisions are locked. Compare counts with the project-level split and summarize disagreements, context requests, unrelated findings, errors and review time. Keep the original held-out round intact after making changes. Use new data for a further independent round.

The label file format is shown below. Replace the example digest with the SHA-256 of the corresponding patch. Accepted decisions are `review`, `no_signal` and `needs_context`. The last decision indicates that the supplied material is insufficient for the target question.

```json
{
  "reviewer": "reviewer-a",
  "decisions": [
    {
      "sha256": "3e9aa804295a90de1d3b14921866133275ad2ad33a11bbeb64385aef31f77bdc",
      "rule": "BSA-13",
      "label": "review",
      "seconds": 45
    }
  ]
}
```

```bash
python3 -B -m evaluation.adjudicate "$WORK/patches" "$WORK/a.json" "$WORK/b.json" \
  --third "$WORK/disputed.json" > "$WORK/score.json"
```

Omit `--third` when the initial labels agree. Results cover the listed patches only. The scorer checks distinct reviewer codes, digest agreement and complete adjudication. It cannot verify reviewer identity, independence, blinding or approval. The [published comparison](evaluation.md) was prepared by the project and does not use this process.
