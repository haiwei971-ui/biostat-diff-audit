# Paired-13 · R context and release checks

**Experimental, advisory use only.** This development replay reuses the [1,000 patches from 100 R projects](holdout7.md). The original blind results and reviewer materials are unchanged. Independent human judgments are pending. Agreement between two inputs to this scanner cannot establish clinical validity or detection accuracy.

## Which result changed?

A new unconditional skip in a directory test was visible in the short patch. With a whole file, conditional calls in neighboring tests competed for the same match. The new matcher separates literal, braced directory tests, reserves unchanged calls by their positions and checks for a deleted condition around a surviving skip. It also checks a change of ownership when the diff retains the skip line and moves the surrounding boundaries. This last check requires both complete, uniquely titled suites on both sides. A title change alone supplies insufficient evidence.

The [previous regression](holdout7-regression.md) used 47 strict review items. The new strict output retains all 47, adds one high-priority skip review and loses none. Short, assisted and strict inputs now agree on all 48 items across 31 patches. Review agreement includes 969 patches with no reviews on either side.

| Measure | Previous default | New default | New assisted |
| --- | ---: | ---: | ---: |
| Parsed short hunks | 1,761/1,765 | 1,761/1,765 | 1,761/1,765 |
| Complete short patches | 997/1,000 | 997/1,000 | 997/1,000 |
| Exact observations against **previous** strict results | 976/1,000 | 985/1,000 | 986/1,000 |
| Exact observations against each version’s strict results | 976/1,000 | **996/1,000** | 997/1,000 |
| Nonempty on at least one side, within version | 55/79 | 64/68 | 64/67 |
| Exact observations plus pending caller tasks, within version | 800/1,000 | **808/1,000** | 809/1,000 |
| Same comparison when either side has work | 44/244 | 50/242 | 50/241 |

All 976 previous default matches remain equal. Nine more agree against the locked reference. Eleven strict observation lists changed. The [machine-readable comparison](../evaluation/holdout7-paired13.json) records the old and new digests and both comparisons. No previous baseline was overwritten.

In default mode 932 pairs have empty observation lists. The scanner still records **271 pending caller checks across 189 patches**, including **174 patches with no observations**. All earlier task locations remain. Nine of twelve previous scope prompts became specific manual tasks at the same line coordinates. These cover sampling weights, column naming, method choices, checklist steps, forwarding, field access, defaults and display scale. The enclosing calls are still unverified.

## Where context matters

- Unedited dynamic calls can no longer supply an unrelated prior location when a unique unchanged span survives. A change to a piped dynamic reader points to the reader line. Reflowing a directly piped literal-only call can preserve the token sequence at the same untouched reader. The scanner never resolves the runtime path.
- Three patches still lack sufficient enclosing context in the short input. They concern a function split, URL construction and the effective default of a method. Digest-bound source assistance resolves the split. Consult both full revisions for the remaining cases.
- One more patch has two incomplete hunks and a single whole-file coverage warning. Two other patches now agree on which revision and line may be missing a closing parenthesis. Those two are still incomplete. The four uncovered hunks in three patches remain in every denominator. Strict parsing completes 997/1,000 files.
- The separate 500-patch regression still covers 1,046/1,046 hunks and agrees on 500/500 observation lists, or 458/500 with caller tasks. Earlier sets remain useful stress tests. In the first 50-patch external set, only 47/50 agree on review locations. Repeated selection edits can lack unique prior sites and a cropped tolerance can point at an argument instead of the assertion. Inspect those changes in whole-file mode.

## Reproduce the comparison

Use a trusted checkout, Python 3.10+ and Git. Prepare the cache outside the checkout using the [original download loop](https://github.com/haiwei971-ui/biostat-diff-audit/blob/71d3caaacf91cfd8289fde28e607a8aac34aac7f/docs/holdout7.md#private-reproduction) through `done`. Keep the first predictions and individual reviews private.

```bash
python3 -B -m unittest discover
python3 -B -m evaluation.paired13 "$cache" --check --git
```

To verify the cross-version numbers as well, use a separate trusted checkout at [7b43bbe](https://github.com/haiwei971-ui/biostat-diff-audit/tree/7b43bbe5b037d3018abb834eda946a4057d18da6). Set `cache` to the absolute cache path and `private` to an existing private directory. Run this block from the older checkout.

```bash
umask 077
python3 -B - "$cache" > "$private/paired12.json" <<'PY'
import sys
from pathlib import Path
from evaluation import blind1000
from evaluation.blind500 import encoded
from evaluation.regression1000 import scan
rows = list(scan(Path(sys.argv[1]), blind1000.manifest()))
sys.stdout.buffer.write(encoded(rows))
PY
```

Return to the paired-13 checkout. Supply the independent [500-case cache](holdout6.md) as `cache500` or omit `--previous` and its value.

```bash
python3 -B -m evaluation.paired13 "$cache" --check --git \
  --baseline "$private/paired12.json" --previous "$cache500"
```

The comparison rejects a changed baseline digest, a changed patch or endpoint order, a lost scope location and a missing prior manual task location. Git reconstructs every strict comparison from the original file bytes without running upstream code.

## Before relying on the result

Use the [Action outputs](github-action.md) or inspect `observations`, `unverified_callers` and parsed coverage together. Resolve outstanding manual checks against approved inputs. Keep a reviewer decision separate from the scanner result. A clean installation must produce matching JSON, Markdown and SARIF on the survival example and return exit 2 for invalid patches. The [installation test](../tests/installed_smoke.py) runs outside the source tree.

Before using these results for a release decision, complete the independent [review process](independent-review.md), adjudicate disagreements and score the frozen predictions. Any estimate for the current development version requires separate unseen evidence. This regression provides no human false-positive or miss rate.
