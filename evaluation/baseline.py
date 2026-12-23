"""Record general auditor findings for the same inputs using a trusted local checkout."""
import argparse
import hashlib
import json
import subprocess
import sys
from itertools import chain

from .evaluate import TESTS, public, read, synthetic


def baseline(script, cache):
    smoke = next(c for c in read(TESTS / "design.json") if c["label"] == "upstream_check")
    cases = chain(synthetic(), public(cache) if cache else (),
                  [("smoke", smoke["id"], smoke["rule"], smoke["label"], smoke["diff"].encode())])
    for suite, key, rule, label, raw in cases:
        proc = subprocess.run([sys.executable, "-IB", script, "--no-config", "--diff-file", "-",
                               "--json", "--report-only"], input=raw, capture_output=True,
                              timeout=15, check=True)
        report = json.loads(proc.stdout)
        if report["version"] != "1.7.0" or report["summary"]["files_changed"] != 1:
            raise ValueError("Unexpected baseline version or file count")
        names = [row["rule"] for row in report["findings"]]
        if suite == "smoke" and rule not in names:
            raise ValueError("Missing general assertion control")
        yield dict(suite=suite, id=key, patch_sha256=hashlib.sha256(raw).hexdigest(), rules=names)


if __name__ == "__main__":
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path, help="Trusted v1.7.0 scripts/audit-diff.py")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    print(json.dumps(list(baseline(args.script, args.cache)), indent=2))
