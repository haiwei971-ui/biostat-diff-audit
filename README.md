# Harvey Biostat Diff Audit

**Experimental · Advisory only · R and Python**

Review statistical code changes that can alter who gets counted, which tests run or how much error a check accepts. Intended for statistical programmers and reviewers working with human or AI-assisted edits in biopharma R&D.

[中文说明](docs/review.zh-CN.md) · [Evaluation notes](docs/evaluation.md) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/workflows/checks.yml) · [Harvey](https://harveyi.com/)

## Same mean, different denominator

```diff
- eligible = frame
+ eligible = frame.dropna(subset=["score"])
```

With scores `[2.0, None, 6.0]`, the mean of observed values stays at 4.0. The row count falls from three to two. A test that checks only the mean will miss this change.

**BSA-06** asks the reviewer to compare row counts and unique units in each group. The analysis plan determines whether the change is appropriate.

## Try the sample

Use Python 3.10+ from a trusted checkout. The scanner uses the standard library and reads a UTF-8 unified diff. It does not import the code in the patch, execute R or access referenced data files.

```bash
git clone https://github.com/haiwei971-ui/biostat-diff-audit.git
cd biostat-diff-audit
python3 -B -m biostat_audit examples/missing.diff
python3 -B -m biostat_audit examples/missing.diff --format json
```

Expect `review`, one `BSA-06` observation on file 1, line 2 and exit 0. The example uses synthetic code only.

To review another checkout, keep the scanner in its own trusted directory. Prepare a patch from two known commits in the analysis repository. Include enough context to parse each function or test. Run the scanner from this repository.

```bash
python3 -B -m biostat_audit /path/to/change.diff --format json
```

Use `-` for stdin. Repeat `--protected-root` to replace the default root `inputs`. Repeat `--frame` to replace the default pandas receiver names `frame` and `df`. These settings should come from a trusted reviewer. Use repository-relative POSIX roots. The scanner does not resolve symlinks.

## Checks in this experiment

| Rule | Review signal | Example |
| --- | --- | --- |
| BSA-01 | Unconditional testthat skip | Added `skip()` or `skip_if(TRUE)` |
| BSA-02 | Test environment changes | Added `skip_on_cran()` or changed `skip_on_os()` |
| BSA-03 | Larger explicit testthat tolerance | `1e-6` to `1e-3` |
| BSA-04 | Looser NumPy assert_allclose limits | Larger `atol` with unchanged `rtol` |
| BSA-05 | Mean excludes missing observations | `na.rm = TRUE` |
| BSA-06 | New or broader row exclusion | `frame.dropna(subset=["score"])` |
| BSA-09 | Protected CSV input reference changes | Fixed snapshot to a mutable alias |
| BSA-10 | R write targets a protected directory | `write.csv(x, "inputs/result.csv")` |

The identifiers match the initial design. Seed changes and rules BSA-11 through BSA-16 remain outside this pilot.

## Read a report

| Status | Interpretation | CLI exit |
| --- | --- | ---: |
| `review` | A supported signal requires human judgment. | 0 |
| `needs_context` | The available context could not resolve at least one check. | 0 |
| `no_signal` | No supported signal was found in the parsed changes. | 0 |
| `error` | Invalid input, unreadable patch or invalid policy. | 2 |

A report can contain both findings and unresolved observations. Check the JSON `needs_context` flag as well as the top-level status. An observation includes a one-based file index in patch order and source line numbers where available. Source lines and filenames are omitted. The report carries UTC time, identifiers for the rule set and SHA-256 digests of the input and policy. Keep the source patch, trusted revision, selected policy and review decision in the appropriate controlled location.

This is a separate companion to [AI Diff Audit](https://github.com/haiwei971-ui/ai-diff-audit). For a combined review, run both tools on identical patch bytes and retain their reports separately. No product dependency or shared schema is required.

## Boundaries

- The unit of comparison is a hunk. Python uses the built-in AST. R uses a limited token scanner with balanced delimiters and literal argument matching. It does not implement the full R grammar or prove that an expression runs.
- Use focused patches. An incomplete function, dynamically computed path or unsupported file can trigger a context request. Other indirect calls, name shadowing, changing imports, cross-hunk moves and runtime branches can still escape detection or cause false positives. A parsed hunk count is not a measure of semantic coverage.
- Only selected calls and argument patterns are covered. Unqualified supported R calls are assumed to use their usual package definitions. The pilot assumes conventional np and pd aliases unless an import is visible. It cannot infer study populations or approved tolerances.
- Limits are 2,000,000 input bytes, 50,000 lines, 32,000 characters per line and 500 file pairs. Supply standard non-combined unified text patches with file headers. Binary diffs, quoted Git paths and metadata-only changes are unsupported.
- The tool cannot identify authorship, infer misconduct, approve changes or establish regulatory compliance. It is an engineering experiment. Do not use its output as a release gate, electronic signature or validated audit trail.

## Reproduce and contribute

```bash
python3 -B -m unittest discover -v
```

The tests include fixed synthetic patches and separate challenge examples. The optional R checks use `Rscript --vanilla tests/semantics.R` with testthat 3.x. See the [evaluation notes](docs/evaluation.md) for scope and limitations.

A useful contribution is a small synthetic before/after pair, the expected decision and a justification. Include an example that should stay quiet when possible. Keep participant records, credentials, proprietary code, identifiers and confidential analysis plans out of public issues.
