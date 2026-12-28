"""Regression tests beyond the labeled comparison sets."""
import json
import subprocess
import sys
import unittest

from biostat_audit import audit
from biostat_audit.audit import RULES
from evaluation.evaluate import HERE, evaluate, extract, metrics, read, synthetic
from tests.test_fixtures import patch


class PhaseTwo(unittest.TestCase):
    def check(self, ext, old, new, expected, **options):
        rec = audit(patch(ext, old, new), **options)
        self.assertEqual([(o["rule"], o["status"]) for o in rec["observations"]], expected)
        return rec

    def test_replay(self):
        rows = list(evaluate(synthetic()))
        self.assertEqual(len(rows), 120)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertEqual(set(RULES[:16]), {r["rule"] for r in rows})
        self.assertEqual(len(RULES), 19)
        for r in rows:
            with self.subTest(case=r["id"]):
                self.assertTrue(r["exact"], r)
        m = metrics(rows)
        self.assertEqual((m["tp"], m["controls"], m["context_exact"]), (48, 48, 24))

    def test_r_deletions_and_unrelated_seed(self):
        old = "set.seed(2)\nx <- 1\nset.seed(8)"
        rec = self.check("R", old, "x <- 1\nset.seed(8)", [("BSA-07", "review")])
        obs = rec["observations"][0]
        self.assertEqual((obs["old_line"], obs["new_line"], obs["priority"]), (1, None, "medium"))
        rec = audit(b"--- a/x.R\n+++ /dev/null\n@@ -1 +0,0 @@\n-set.seed(2)\n")
        self.assertTrue(rec["needs_context"])
        self.assertEqual(rec["status"], "review")

    def test_r_seed_configuration(self):
        old = "set.seed(2, kind='Mersenne-Twister')"
        new = "set.seed(2, kind='Super-Duper')"
        rec = self.check("R", old, new, [("BSA-07", "review")])
        self.assertIn("configuration", rec["observations"][0]["summary"])
        self.assertNotIn("Super-Duper", json.dumps(rec))
        self.check("R", old, "set.seed(2, kind=cfg)", [("BSA-07", "needs_context")])
        self.check("R", "other::set.seed(1)", "other::set.seed(2)", [])

    def test_removed_argument_without_added_line(self):
        self.check("py", "g = np.random.default_rng(\n  2\n)", "g = np.random.default_rng(\n)",
                   [("BSA-08", "review")])
        old = "x = a.merge(\n b, on='k',\n validate='m:1',\n)"
        self.check("py", old, old.replace(" validate='m:1',\n", ""), [("BSA-13", "review")])
        self.check("R", "p.adjust(p,\n method='BH'\n)", "p.adjust(p,\n)",
                   [("BSA-16", "needs_context")])

    def test_generator_scope(self):
        self.check("py", "g = np.random.default_rng()", "g = np.random.default_rng(17)", [])
        self.check("py", "g = default_rng(4)", "g = default_rng(3)", [("BSA-08", "needs_context")])
        self.check("py", "g = np.random.default_rng(1)", "g = np.random.default_rng(False)",
                   [("BSA-08", "needs_context")])
        self.check("py", "import other as np\ng=np.random.default_rng(2)",
                   "import other as np\ng=np.random.default_rng(1)", [])
        self.check("py", "g=np.random.RandomState(5)", "g=np.random.default_rng(5)",
                   [("BSA-08", "review")])

    def test_predicate_only_when_in_scope(self):
        self.check("R", "list(keep=x)", "list(keep=y)", [])
        self.check("R", "keep <- a &\n b", "keep <- a &\n c", [("BSA-11", "review")])
        self.check("R", "keep <- active", "keep <- active & day <= 2", [("BSA-14", "review")])
        self.check("R", "dplyr::filter(x, day < 2)", "dplyr::filter(x, day <= 2)", [("BSA-14", "review")])
        self.check("R", "keep <- a & b", "keep <- a & b # x < 2", [])
        self.check("R", "keep <- a & b", "keep <- a & b\n# a", [])
        self.check("R", "in_window <- day < 1", "in_window <- day < 1 + offset",
                   [("BSA-14", "needs_context")])

    def test_policy(self):
        self.check("R", "mask <- a", "mask <- b", [("BSA-11", "review")], filters=("mask",))
        self.check("R", "span <- t < 5", "span <- t < 6", [("BSA-14", "review")], windows=("span",))
        old, new = "n = len(rows)", "n = rows['private_unit'].nunique()"
        rec = self.check("py", old, new, [("BSA-12", "review")], frames=("rows",), denominators=("n",))
        self.assertNotIn("private_unit", json.dumps(rec))
        # Name inference: "n" is recognized as a denominator target even
        # without an explicit policy entry (policy names are hints).
        other = self.check("py", old, new, [("BSA-12", "review")], frames=("rows",))
        self.assertNotEqual(rec["policy_sha256"], other["policy_sha256"])
        with self.assertRaises(ValueError):
            audit(patch("R", "a", "b"), filters=("both",), windows=("both",))

    def test_merge_diagnostics(self):
        rec = audit((HERE.parent / "examples/merge.diff").read_bytes())
        self.assertEqual(len(rec["observations"]), 1)
        row = rec["observations"][0]
        self.assertEqual((row["rule"], row["status"]), ("BSA-13", "review"))
        for word in ("keys", "join type", "uniqueness"):
            self.assertIn(word, row["summary"])
        a = "x=a.merge(b,on='k',validate='1:m')"
        self.check("py", a, a.replace("1:m", "m:1"), [("BSA-13", "review")])
        self.check("py", a, "x=pd.merge(a,b,on='k',validate='1:1')", [])
        self.check("py", a, "x=a.merge(b,on='k',validate=policy)", [("BSA-13", "needs_context")])
        self.check("py", a, "x=a.merge(b)", [("BSA-13", "needs_context")])

    def test_fill_and_denominator_are_independent(self):
        old = "denom=len(df)\nx=df['score']"
        new = "denom=df['key'].nunique()\nx=df['score'].fillna(0)"
        self.check("py", old, new, [("BSA-12", "review"), ("BSA-15", "review")])
        self.check("py", "pass", "df['score'].ffill()", [])
        self.check("py", "pass", "x=df['score'].ffill(limit=threshold)", [("BSA-15", "needs_context")])
        self.check("py", "x=df['value']", "x=df['value'].ffill()", [("BSA-15", "review")],
                   columns=("value",))

    def test_adjustment(self):
        self.check("R", "p.adjust(p,'BH')", "p.adjust(q,'BY')", [("BSA-16", "needs_context")])
        self.check("R", "p.adjust(p,'BH')", "p.adjust(p,'mystery')", [("BSA-16", "needs_context")])
        self.check("R", "p.adjust(p,'BH')", "stats::p.adjust('fdr', p=p)", [])

    def test_cli_policy(self):
        cmd = [sys.executable, "-B", "-m", "biostat_audit", "--format", "json",
               "--analysis-column", "value", "--filter-name", "selected",
               "--window-name", "span", "--denominator", "total"]
        raw = patch("py", "x=df['value']", "x=df['value'].fillna(1)")
        raw += patch("R", "selected <- x", "selected <- y")
        proc = subprocess.run(cmd, input=raw, capture_output=True, check=True)
        self.assertEqual([r["rule"] for r in json.loads(proc.stdout)["observations"]], ["BSA-15", "BSA-11"])


class Scoring(unittest.TestCase):
    def test_wrong_rule_extra_observation_and_failure(self):
        def wrong(raw):
            if raw == b"bad":
                raise ValueError()
            return {"status": "review", "observations": [
                {"rule": "BSA-12", "status": "review"}, {"rule": "coverage", "status": "needs_context"}]}
        cases = [("test", "1", "BSA-13", "review", b"x"),
                 ("test", "2", "BSA-12", "no_signal", b"y"),
                 ("test", "3", "BSA-12", "review", b"z"),
                 ("test", "4", "BSA-12", "needs_context", b"bad")]
        m = metrics(list(evaluate(cases, wrong)))
        self.assertEqual((m["tp"], m["fn"], m["fp"], m["errors"], m["exact"]), (1, 1, 1, 1, 0))
        self.assertEqual((m["fpr"], m["fnr"]), (1, 0.5))
        self.assertIsNone(metrics([])["fpr"])
        self.assertIsNone(metrics([])["fnr"])

    def test_manifest_and_digest_mismatch(self):
        cases = read(HERE / "public.json")
        self.assertEqual(len({c["patch_sha256"] for c in cases}), 10)
        c = cases[0]
        data = dict(sha=c["sha"], files=[dict(filename=c["file"], patch="-modified " + c["minus"])])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            extract(c, data)
