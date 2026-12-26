"""Synthetic R and Python edits, plus a disposable offline Git repository."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from biostat_audit import audit
from biostat_audit.repository import diff_commits
from tests.test_fixtures import patch


class Statistics(unittest.TestCase):
    def check(self, old, new, expected, ext="R", **kwargs):
        report = audit(patch(ext, old, new), **kwargs)
        self.assertEqual(report["parsed_hunks"], 1)
        self.assertEqual([(o["rule"], o["status"]) for o in report["observations"]], expected)
        return report

    def test_documented_example(self):
        raw = (Path(__file__).resolve().parents[1] / "examples/statistical.diff").read_bytes()
        result = audit(raw, preset="cdisc")
        self.assertEqual([(o["rule"], o["new_line"]) for o in result["observations"]],
                         [("BSA-09", 1), ("BSA-11", 3), ("BSA-13", 4), ("BSA-12", 5)])
        self.assertFalse(result["needs_context"])
        self.assertEqual(len(audit(raw)["observations"]), 3)

    def test_pipes(self):
        for pipe in ("|>", "%>%"):
            with self.subTest(pipe=pipe):
                old = 'd ' + pipe + '\n  dplyr::filter(SAFFL == "Y")'
                self.check(old, old.replace("SAFFL", "ITTFL"), [("BSA-11", "review")])
                self.check(old, old.replace(pipe, "%>%" if pipe == "|>" else "|>"), [])
                old = "x " + pipe + " mean()"
                self.check(old, old[:-1]+"na.rm=TRUE)", [("BSA-05", "review")])
                old = "d " + pipe + " filter(day < 6, flag == 1)"
                self.check(old, old.replace("<", "<="), [("BSA-14", "review")])
                self.check("x " + pipe + " stats::filter(a)", "x " + pipe + " stats::filter(b)", [])

    def test_pipe_chain(self):
        old = '''out <- a |>
  filter(flag == 1) |>
  left_join(b, by = c("id", "visit")) |>
  summarise(denom = n_distinct(id))'''
        new = old.replace("== 1", "== 0").replace(', "visit"', "").replace("n_distinct(id)", "n()")
        report = self.check(old, new, [(r, "review") for r in ("BSA-11", "BSA-13", "BSA-12")])
        self.assertEqual([r["new_line"] for r in report["observations"]], [2, 3, 4])

    def test_join_syntax(self):
        old = 'dplyr::left_join(a, b, by=c("i","t"), relationship="many-to-one")'
        new = 'a |> dplyr::inner_join(b, by="i")'
        r = self.check(old, new, [("BSA-13", "review")])
        for reason in ("keys", "join type", "uniqueness"):
            self.assertIn(reason, r["observations"][0]["summary"])
        self.check(old, old.replace('c("i","t")', 'dplyr::join_by(t, i)'), [])
        self.check(old, old.replace('c("i","t")', 'key_vector'), [("BSA-13", "needs_context")])
        self.check(old, old.replace('many-to-one', 'one-to-one'), [])
        self.check(old, old.replace('c("i","t")', 'join_by(i >= j)'), [("BSA-13", "needs_context")])
        a = 'left_join(a, b, by=c(x="y"))'
        self.check(a, 'a %>% left_join(b, by=join_by(x == y))', [])
        self.check(a, a.replace('x="y"', 'x="z"'), [("BSA-13", "review")])
        self.check('other::left_join(a,b,by="a")', 'other::left_join(a,b,by="b")', [])

    def test_join_types(self):
        for name in ("left", "right", "inner", "full", "semi", "anti"):
            old = f'a %>% {name}_join(b, by="id")'
            with self.subTest(name=name):
                self.check(old, old.replace('"id"', '"other"'), [("BSA-13", "review")])

    def test_counting_units(self):
        a = "denom <- dplyr::n_distinct(d$USUBJID)"
        for b in ("denom <- nrow(d)", "denom <- n_distinct(d$ID)", "denom <- n_distinct(d$USUBJID, na.rm=TRUE)"):
            self.check(a, b, [("BSA-12", "review")])
        self.check(a, "denom <- d$USUBJID %>% n_distinct(na.rm=FALSE)", [])
        self.check(a, "denom <- n_distinct(f(x))", [("BSA-12", "needs_context")])
        a = "d |> summarise(n = n_distinct(id, visit))"
        self.check(a, a.replace("id, visit", "id"), [("BSA-12", "review")])
        self.check(a, a.replace("id, visit", "visit, id"), [])

    def test_dataset_references(self):
        for ext, call in (
                ("R", 'a <- haven::read_sas(data_file="secretA.sas7bdat")'),
                ("R", 'a <- haven::read_xpt("secretA.xpt")'),
                ("R", 'a <- read_xpt(file="secretA.xpt")'),
                ("R", 'a <- arrow::read_parquet("secretA.parquet")'),
                ("py", 'a = pd.read_sas("secretA.xpt", format="xport")'),
                ("py", 'import pandas as p\na=p.read_parquet(path="secretA.parquet")'),
                ("py", 'from pyreadstat import read_xport as rx\na,meta=rx("secretA.xpt")')):
            with self.subTest(call=call):
                changed = call.replace("secretA", "secretB")
                default = self.check(call, changed, [], ext)
                r = self.check(call, changed, [("BSA-09", "review")], ext, preset="cdisc")
                self.assertNotIn("secret", json.dumps(r))
                self.assertNotEqual(default["policy_sha256"], r["policy_sha256"])
                self.check(call, call.replace("secretA", "./secretA"), [], ext, preset="cdisc")

    def test_pipe_left_side_only(self):
        a = 'denom <- d$USUBJID |>\n  n_distinct()'
        self.check(a, a.replace("USUBJID", "ROWID"), [("BSA-12", "review")])
        a = '"inputs/old.xpt" |>\n  haven::read_xpt()'
        self.check(a, a.replace("old", "new"), [("BSA-09", "review")], preset="cdisc")
        a = 'a %>% left_join(., b, by="id")'
        self.check(a, a.replace("id", "other"), [("BSA-13", "review")])

    def test_preset_overrides(self):
        self.check('a <- foreign::read_xpt("x")', 'a <- foreign::read_xpt("y")', [], preset="cdisc")
        self.check('a <- read_xpt("x")', 'a <- read_xpt(input)', [("BSA-09", "needs_context")], preset="cdisc")
        self.check('a <- read_sas("x")', 'a <- read_sas("../y")', [("BSA-09", "needs_context")], preset="cdisc")
        self.check('x=pd.read_parquet("a")', 'x=pd.read_parquet(params.path)',
                   [("BSA-09", "needs_context")], "py", preset="cdisc")
        a = 'y = adlb["AVAL"]'
        self.check(a, a + ".fillna(0)", [("BSA-15", "review")], "py", preset="cdisc")
        self.check(a, a + ".fillna(0)", [], "py", preset="cdisc", columns=("other",))
        with self.assertRaises(ValueError):
            audit(patch("py", "x", "y"), preset="unknown")


class LocalRepo(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.repo = Path(root.name) / "local checkout"
        self.repo.mkdir()

        def git(*args):
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                            *args], cwd=self.repo, env=env, stderr=subprocess.DEVNULL)

        git("init", "-q")
        self.path = self.repo / "demo.py"
        for index in (1, 2):
            self.path.write_text("def example():\n    import pandas as pd\n" + "    pass\n"*6 +
                                 f'    return pd.read_sas("private_{index}.xpt")\n')
            git("add", "demo.py")
            git("commit", "-q", "-m", "synthetic")
        self.path.write_text("uncommitted = True\n")
        self.git = git

    def test_local_git_and_cli(self):
        raw, comparison = diff_commits(self.repo, "HEAD~1")
        self.assertIn(b" def example():", raw)
        self.assertNotIn(b"uncommitted", raw)
        self.assertEqual(comparison["base_commit"], self.git("rev-parse", "HEAD~1").decode().strip())
        cmd = [sys.executable, "-B", "-m", "biostat_audit", "--repo", str(self.repo), "--base", "HEAD~1",
               "--head", "HEAD", "--preset", "cdisc", "--format", "json"]
        proc = subprocess.run(cmd, capture_output=True, check=True)
        result = json.loads(proc.stdout)
        self.assertEqual(result["comparison"], comparison)
        self.assertEqual(result["patch_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["observations"][0]["rule"], "BSA-09")
        self.assertNotIn(b"private_", proc.stdout)
        self.assertNotIn(str(self.repo), str(result))
        self.assertEqual(self.path.read_text(), "uncommitted = True\n")

    def test_whole_file_cli_compares_only_committed_content(self):
        for value in (1, 2):
            self.path.write_text("# first line\n" + "# pad\n"*20 + f"seed = {value}\n" + "# pad\n"*20 + "# last line\n")
            self.git("add", "demo.py")
            self.git("commit", "-qm", "snapshot")
        self.path.write_text("uncommitted = True\n")
        raw, comparison = diff_commits(self.repo, "HEAD~1", whole_file=True)
        self.assertIn(b" # first line", raw)
        self.assertIn(b" # last line", raw)
        self.assertNotIn(b"uncommitted", raw)
        cmd = [sys.executable, "-B", "-m", "biostat_audit", "--repo", str(self.repo),
               "--base", "HEAD~1", "--whole-file", "--format", "json"]
        report = json.loads(subprocess.check_output(cmd))
        self.assertEqual(report["comparison"], comparison)
        self.assertEqual(report["patch_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(report["context_mode"], "strict")
        self.assertEqual(report["parsed_hunks"], 1)
        self.assertEqual(report["recovered_hunks"], 0)

    def test_ref_errors_and_empty_diff(self):
        for ref in ("HEAD", "--help", "missing", "", "HEAD~1 --stat"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                diff_commits(self.repo, ref)
        for flags in (["--whole-file"], ["--repo", str(self.repo)], ["--base", "HEAD"],
                      ["--repo", str(self.repo), "--base", "HEAD~1", "-"]):
            proc = subprocess.run([sys.executable, "-B", "-m", "biostat_audit", *flags], capture_output=True)
            self.assertEqual(proc.returncode, 2)
