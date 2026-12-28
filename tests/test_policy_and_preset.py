"""Tests for shared version metadata, JSON policy loading, ADaM preset frames, and pandas unique counts."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from biostat_audit import __version__, audit
from biostat_audit.policy import load_policy
from biostat_audit.sarif import TOOL_VERSION
from tests.test_fixtures import patch

ROOT = Path(__file__).resolve().parents[1]


class PolishTests(unittest.TestCase):
    def test_version_matches_pyproject_sarif_and_cli(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, flags=re.M)
        self.assertIsNotNone(match)
        self.assertEqual(__version__, match.group(1))
        self.assertEqual(TOOL_VERSION, __version__)
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "biostat_audit", "--version"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn(__version__, proc.stdout)

    def test_policy_file_loading_validation_and_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy_path = Path(tmp) / "policy.json"
            policy_path.write_text(json.dumps({
                "protected_roots": ["snapshot"],
                "frames": ["study"],
                "denominators": ["big_n"],
                "columns": ["CHG"],
            }), encoding="utf-8")
            loaded = load_policy(policy_path)
            self.assertEqual(loaded["roots"], ("snapshot",))
            self.assertEqual(loaded["frames"], ("study",))

            raw = patch("py", "big_n = len(study)", 'big_n = study["USUBJID"].nunique()')
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "biostat_audit", "--policy", str(policy_path), "--format", "json"],
                input=raw, capture_output=True, check=True,
            )
            rep = json.loads(proc.stdout)
            self.assertEqual([(o["rule"], o["status"]) for o in rep["observations"]], [("BSA-12", "review")])

            # Explicit CLI flag overrides the corresponding policy file entry.
            raw_override = patch("py", "total = len(study)", 'total = study["USUBJID"].nunique()')
            proc2 = subprocess.run(
                [sys.executable, "-B", "-m", "biostat_audit", "--policy", str(policy_path),
                 "--denominator", "total", "--format", "json"],
                input=raw_override, capture_output=True, check=True,
            )
            rep2 = json.loads(proc2.stdout)
            self.assertEqual([(o["rule"], o["status"]) for o in rep2["observations"]], [("BSA-12", "review")])
            self.assertNotEqual(rep["policy_sha256"], rep2["policy_sha256"])

            for bad in ('["a"]', '{"unknown": ["x"]}', '{"frames": []}', '{"frames": [1]}',
                        '{"frames": ["x"], "frames": ["y"]}', '{"columns": [" "]}'):
                bad_path = Path(tmp) / "bad.json"
                bad_path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_policy(bad_path)

    def test_cdisc_preset_includes_adtte_and_adrs(self):
        for frame in ("adtte", "ADTTE", "adrs", "ADRS"):
            with self.subTest(frame=frame):
                raw = patch("py", f"denom = len({frame})", f'denom = {frame}["USUBJID"].nunique()')
                rep = audit(raw, preset="cdisc")
                self.assertEqual([(o["rule"], o["status"]) for o in rep["observations"]], [("BSA-12", "review")])

    def test_python_len_unique_vs_nunique_and_rows(self):
        raw_rows = patch("py", "denom = len(df)", 'denom = len(df["USUBJID"].unique())')
        rep_rows = audit(raw_rows)
        self.assertEqual([(o["rule"], o["status"]) for o in rep_rows["observations"]], [("BSA-12", "review")])

        # len(s.unique()) counts NaN while s.nunique() drops NaN by default.
        raw_nan = patch("py", 'denom = df["USUBJID"].nunique()', 'denom = len(df["USUBJID"].unique())')
        rep_nan = audit(raw_nan)
        self.assertEqual([(o["rule"], o["status"]) for o in rep_nan["observations"]], [("BSA-12", "review")])

        # Explicit dropna=False matches len(s.unique()) and stays quiet.
        raw_eq = patch("py", 'denom = df["USUBJID"].nunique(dropna=False)', 'denom = len(df["USUBJID"].unique())')
        rep_eq = audit(raw_eq)
        self.assertEqual(rep_eq["observations"], [])
