# Contributing

Thanks for helping improve this advisory scanner. It is an engineering
experiment: it never approves changes and does not establish regulatory
compliance.

## Ground rules

- Keep the runtime dependency-free: Python standard library only.
- Never execute code found in a diff, and never open paths named by a diff.
- Ambiguity degrades to `needs_context`, not to a guessed finding.
- Reports stay data-minimized: no source lines, paths redacted by default.

## Useful contributions

A small synthetic before/after pair, the expected decision and a
justification. Include an example that should stay quiet when possible.
Keep participant records, credentials, proprietary code, identifiers and
confidential analysis plans out of public issues and pull requests.

## Development

```bash
python3 -B -m unittest discover -v
python3 -B -m evaluation.evaluate
```

Add a test for every behavior change, including a negative control.
Name test files by topic (for example `test_survival.py`), not by the
iteration that introduced them.

## Waivers and baselines

Waivers live in the trusted policy file and must carry a reason and an
expiry date; expired waivers stop applying and are reported. Do not add
permanent suppressions to silence a rule class — narrow the waiver to a
rule plus a path or fingerprint instead.
