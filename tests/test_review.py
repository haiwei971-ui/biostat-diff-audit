import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

from biostat_audit import audit
from biostat_audit.patch import InvalidDiff, LIMIT
from tests.test_fixtures import patch


class Review(unittest.TestCase):
    def check(self, ext, before, after, expected, **kwargs):
        rec = audit(patch(ext, before, after), **kwargs)
        self.assertEqual([(o["rule"], o["status"]) for o in rec["observations"]], expected)
        return rec

    def test_r_literals_and_namespaces(self):
        self.check('R', "x <- 1", 'note <- "skip()"\nother::skip()\n# skip()', [])
        self.check('R', "x <- 1", "if (flag) { testthat::skip('x') }",
                   [('BSA-01', 'needs_context')])
        self.check('R', "x <- 1", "skip_if_not(FALSE)", [('BSA-01', 'review')])

    def test_conditional_skip_changes(self):
        self.check("R", "skip_on_cran()", "if (flag) skip_on_cran()",
                   [("BSA-02", "needs_context")])
        self.check("R", "if (flag) testthat::skip()", "testthat::skip()",
                   [("BSA-01", "review")])

    def test_file_removal(self):
        raw = b"--- a/analysis.R\n+++ /dev/null\n@@ -1 +0,0 @@\n-mean(x)\n"
        rec = audit(raw)
        self.assertEqual(rec["status"], "needs_context")
        self.assertEqual(rec["observations"][0]["old_line"], 1)

    def test_unrelated_change_preserves_skip(self):
        self.check("R", 'skip("x")\nx <- 1', 'skip("x")\nx <- 2', [])

    def test_r_multiline_argument(self):
        self.check("R", "a <- base::mean(c(1, NA), na.rm=FALSE)",
                   "a <- base::mean(\n  c(1, NA), # comment\n  na.rm = TRUE\n)",
                   [('BSA-05', 'review')])

    def test_two_unknowns_are_not_a_pass(self):
        self.check("R", "mean(x, na.rm=a)", "mean(x, na.rm=b)",
                   [('BSA-05', 'needs_context')])

    def test_different_tests_do_not_share_tolerances(self):
        before = 'test_that("first", {expect_equal(x,y,tolerance=0.01)})'
        after = 'test_that("second", {expect_equal(x,y,tolerance=0.1)})'
        self.check('R', before, after, [('BSA-03', 'needs_context')])

    def test_implicit_tolerance(self):
        self.check("R", "expect_equal(x,y)", "expect_equal(x,y,tolerance=0.01)",
                   [('BSA-03', 'needs_context')])

    def test_inplace(self):
        self.check('py', "pass", "df.dropna(inplace=True)", [('BSA-06', 'review')])
        self.check('py', "pass", "df.dropna()", [])
        self.check('py', "pass", "out = df.dropna(axis=1)", [])
        self.check('py', "pass", "out = df.dropna(thresh=2)", [('BSA-06', 'needs_context')])

    def test_how_all(self):
        old = "y = df.dropna(subset=['a'], how='all')"
        new = "y = df.dropna(subset=['a','b'], how='all')"
        self.check("py", old, new, [])
        self.check("py", new, old, [('BSA-06', 'review')])

    def test_configurable_frames(self):
        new = 'out = study.dropna()'
        old = 'out = study'
        r1 = self.check("py", old, new, [('BSA-06', 'needs_context')])
        r2 = self.check("py", old, new, [('BSA-06', 'review')], frames=('study',))
        self.assertNotEqual(r1['policy_sha256'], r2['policy_sha256'])

    def test_custom_root(self):
        self.check('R', "write.csv(x,'out/y')", "write.csv(x,'archive/z')",
                   [('BSA-10', 'review')], roots=('archive',))
        self.check('R', "write.csv(x,'out/y')", "write.csv(x,'out/../inputs/z')",
                   [('BSA-10', 'needs_context')])
        self.check('py', "x = pd.read_csv('a')", "x = pd.read_csv('b')", [])
        with self.assertRaises(ValueError):
            audit(patch('R', "x", "y"), roots=("../",))

    def test_aliased_import(self):
        old = 'from numpy.testing import assert_allclose as check\ncheck(x,y,1e-3,0.0)'
        self.check('py', old, old.replace("1e-3", "1e-2"), [('BSA-04', 'review')])

    def test_ambiguous_pairing(self):
        old = 'expect_equal(x,y,tolerance=.1)\nexpect_equal(x,y,tolerance=.2)'
        new = 'expect_equal(x,y,tolerance=.3)'
        self.check('R', old, new, [('BSA-03', 'needs_context')])

    def test_context_flags_and_file_indexes(self):
        raw = patch("py", "out = df", "out = df.dropna()") + patch("txt", "a", "b")
        rec = audit(raw)
        self.assertEqual(rec['status'], 'review')
        self.assertTrue(rec['needs_context'])
        self.assertEqual(rec['parsed_hunks'], 1)
        self.assertEqual([i["file_index"] for i in rec["observations"]], [1, 2])
        self.assertEqual(rec['patch_sha256'], hashlib.sha256(raw).hexdigest())

    def test_line_coordinates(self):
        raw = b'--- a/a.R\n+++ b/a.R\n@@ -20 +20 @@\n-mean(x)\n+mean(x,na.rm=TRUE)\n'
        raw += b'@@ -32 +32 @@\n-a()\n+skip()\n'
        rec = audit(raw.replace(b"\n", b"\r\n"))
        self.assertEqual([i["new_line"] for i in rec["observations"]], [20, 32])
        self.assertEqual(rec["hunks"], 2)

    def test_unparseable_input(self):
        for ext in ('R', 'py'):
            self.check(ext, 'x()', 'x(', [('coverage', 'needs_context')])

    def test_invalid_patch(self):
        for raw in [b'', b'hello', b'\0', b'.'*(LIMIT+1),
                    b'--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n',
                    b'--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n+b\n+c\n']:
            with self.assertRaises(InvalidDiff):
                audit(raw)

    def test_no_source_execution_or_path_disclosure(self):
        code = 'raise RuntimeError("SYNTHETIC_MARKER")\nout = df.dropna()'
        raw = patch("py", 'pass', code).replace(b'unit.py', b'PRIVATE_NAME.py')
        report = audit(raw)
        self.assertEqual(report['status'], 'review')
        self.assertNotIn('SYNTHETIC_MARKER', json.dumps(report))
        self.assertNotIn('PRIVATE_NAME', json.dumps(report))

    def test_cli(self):
        cmd = [sys.executable, '-B', '-m', 'biostat_audit']
        raw = (Path(__file__).parents[1] / 'examples/missing.diff').read_bytes()
        success = subprocess.run(cmd, input=raw, capture_output=True, check=True)
        self.assertIn(b"BSA-06", success.stdout)
        for value, status, code in [(raw, "review", 0), (b"bad", "error", 2)]:
            proc = subprocess.run(cmd + ["--format", "json"], input=value, capture_output=True)
            self.assertEqual(proc.returncode, code)
            self.assertEqual(json.loads(proc.stdout)["status"], status)
