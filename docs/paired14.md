# Paired-14 · What still needs review?

**242 of the 1,000 short patches still need attention.** The same 242 patches required attention under [paired-13](paired13.md). The scanner now gives a more specific reason on four patches. None of the prior review items or pending task locations disappeared.

Use this scanner for advisory review. These are development results from the [same 100 R projects](holdout7.md). The scanner compares its own output on different amounts of context. The study has no independent human accuracy estimate yet.

## Results

| Measure | Paired-13 default | Paired-14 default | Paired-14 with verified source |
| --- | ---: | ---: | ---: |
| Parsed short hunks | 1,761/1,765 | 1,761/1,765 | 1,761/1,765 |
| Complete short patches | 997/1,000 | 997/1,000 | 997/1,000 |
| Review items with matching rules and lines | 48/48 | 48/48 | 48/48 |
| Exact lists against unchanged paired-13 strict output | 996/1,000 | 999/1,000 | 999/1,000 |
| Exact lists against each version’s own strict output | 996/1,000 | 1,000/1,000 | 1,000/1,000 |
| Nonempty on at least one side, within version | 64/68 | 65/65 | 65/65 |
| Observation lists plus outstanding caller checks | 808/1,000 | 809/1,000 | 810/1,000 |
| Same measure when either side has work | 50/242 | 51/242 | 51/241 |
| Pending caller checks | 271 | 274 | 273 |
| Patches with only those checks | 174 | 177 | 176 |

The new default has **935 empty observation pairs**. Of the 65 pairs with observations, 31 patches have review findings and 34 only request context. Another 177 short patches have caller tasks alone. Of the 242 patches needing attention, 191 have at least one caller task. Some have both tasks and observations. The strict whole-file scanner has no cropped-caller tasks.

We preserved the original [blind replay](holdout7.md), the [paired-13 record](../evaluation/holdout7-paired13.json) and their prediction digests. The [new aggregate](../evaluation/holdout7-paired14.json) includes the comparison with the locked output. The separate 500-patch replay still matches 500/500 lists, or 458/500 with caller checks.

## Why four lists changed

- **One diagnostic changed in strict mode.** A broken endpoint contained an open call before a repeated block and a second group of repeated closing braces. A generic whole-file warning pointed to the first line. Both inputs now report the two affected locations separately. The scanner examines only visible, repeated structural edits. An unexplained edit keeps the fallback diagnostic. No characters are inserted to make malformed source parse.
- **Three generic scope observations became manual checks.** One retains the old expression in a function split with a visible helper call. One moves literal route segments into a separately defined builder. One replaces an interactive setter default and its fallback with the same flag. Each task preserves the old and new coordinates, links a supporting hunk and keeps the caller unverified. The assisted scanner already had sufficient prefix evidence for the function split. It transfers two tasks.
- **Four hunks across three files remain unparsed.** These include the two diagnostic sites above and two patches with a suspected missing closing parenthesis in a function signature. All remain in the denominators. Independent R syntax tests use only fixed synthetic strings.

## Review before sign-off

Start with `attention_required` in JSON or SARIF run properties, the Markdown summary, or `attention-required` in the Action. The same flag covers observations, incomplete parsing and pending caller checks. In a `no_signal` report with attention required, open `boundary_recovery`, inspect every `caller_verified: false` entry and follow its `qc_check` against both complete revisions. The `needs_context` field still describes observations alone. Exit status zero means the tool produced a report.

## Reproduce

Use Python 3.10+ and Git. Populate an off-repository cache using the [original download loop](https://github.com/haiwei971-ui/biostat-diff-audit/blob/71d3caaacf91cfd8289fde28e607a8aac34aac7f/docs/holdout7.md#private-reproduction) through `done`. Run the following commands from the checkout containing this report.

```bash
python3 -B -m unittest discover
python3 -B -m evaluation.paired14 "$cache" --check --git
```

For the prior comparison, set `cache` and `private` to absolute paths outside the repository. From a separate trusted [paired-13 checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/cb5590e5058511c50fd624cbc7cf062a542036f4), regenerate the earlier results privately.

```bash
umask 077
python3 -B - "$cache" > "$private/paired13.json" <<'PY'
import sys
from pathlib import Path
from evaluation import blind1000
from evaluation.blind500 import encoded
from evaluation.paired13 import scan
rows = list(scan(Path(sys.argv[1]), blind1000.manifest()))
sys.stdout.buffer.write(encoded(rows))
PY
```

Return to paired-14. Supply the [separate 500-patch cache](holdout6.md) or omit `--previous` and its value.

```bash
python3 -B -m evaluation.paired14 "$cache" --check --git \
  --baseline "$private/paired13.json" --previous "$cache500"
```

The runner verifies identities and order, input and result digests, all prior review locations, prior task coordinates, coverage counts and which patches still need attention. The Git check reconstructs the strict inputs from the original file bytes without executing upstream code.

## Independent review remains open

Before distribution, place the three original downloads (`Harvey-1000-A.html`, `Harvey-1000-B.html` and `Harvey-1000-Coordinator.zip`) in a private directory. Run this check from the current checkout. It compares all three files with the recorded SHA-256 digests without unpacking the coordinator archive. Exit 0 confirms the expected bytes. Exit 2 lists the expected names to check. Add `--zh` for Chinese instructions.

```bash
python3 -B -m evaluation.review_status "$packets" --check-packets
```

Give each initial reviewer only the corresponding HTML file. Keep the coordinator archive, scanner output, repository links and any other reviewer's work separate.

Keep packets, reviewer codes, token mappings, reasons and predictions private. Follow the [locked review protocol](../evaluation/holdout7.md#human-endpoint). Each of two independent reviewers assesses the full round. A third reviewer resolves differences in judgment or primary rule. The coordinator can check the returns in a private directory containing `key.json` and completed `Harvey-1000-A-final.json` and `Harvey-1000-B-final.json` files. Include `Harvey-1000-C-final.json` only for adjudication.

```bash
python3 -B -m evaluation.review_status "$private"
```

| Exit | Meaning |
| --- | --- |
| 0 | The returns are structurally ready to lock. The coordinator still verifies independence. |
| 1 | An initial return or adjudication is pending. |
| 2 | The key, assignment or return failed validation. Retain the originals for private inspection. |

The returns check consumes the original final JSON exports only. Use regular files of at most 16 MiB each. Browser copies such as `Harvey-1000-A-final (1).json` can leave stale results in place. Resolve any ambiguity privately and put only the intended originals in a fresh directory. Drafts do not count.

This check never opens predictions or writes decisions. Follow the coordinator instructions to lock the decisions before scoring the **original frozen scanner**. These labels cannot establish unseen performance for paired-14. Independent evaluation of the new version requires new data.
