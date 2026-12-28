"""Synthetic positive, negative and end-to-end controls for pinned R caller replay."""
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from biostat_audit import audit, caller_context as context
from biostat_audit.patch import parse
from biostat_audit.repository import committed_blob
from biostat_audit.verification import VerificationError, handoff, plan
from biostat_audit.verify import execute
from .test_verification import PAIR, WHOLE, CALLER, ROOT


TEST = 'test_that("Hidden title", {\n  x <- 1\n  x <- 2\n  x <- 3\n  expect_equal(x, 3)\n})\n'
PRIOR = 'context("hidden label")\n\n' + TEST
NAME = "private.R"


def diff(a, b, n=3, name=NAME):
    return ("\n".join(unified_diff(a.splitlines(), b.splitlines(), "a/"+name, "b/"+name,
                                   n=n, lineterm="")) + "\n").encode()


def run(a, b, raw=None, reader=None):
    inputs = {"primary": (raw or diff(a, b), PAIR), "whole": (diff(a, b, 50000), WHOLE)}
    return plan(inputs, blob_reader=reader or (lambda label: (a.encode(), b.encode())))


class CallerEvidence(unittest.TestCase):
    def confirmed(self, receipt, bundles, method):
        self.assertIs(receipt["caller_checks_match"], False)
        self.assertIs(receipt["observations_and_callers_match"], False)
        self.assertEqual(receipt["caller_replay"], dict(attempted=1, restored=1, remaining=0,
                         caller_checks_match=True, observations_and_callers_match=True))
        self.assertIn("review_restored_context", receipt["next_actions"])
        self.assertNotIn("check_callers", receipt["next_actions"])
        self.assertTrue(receipt["attention_required"])
        self.assertIsNone(receipt["reviewer_decision"])
        files = bundles["primary"]
        self.assertEqual(json.loads(files["report.json"])["unverified_callers"], 1)
        self.assertIn(sha256(files["callers.json"]).hexdigest().encode()+b"  callers.json\n", files["SHA256SUMS"])
        row, = json.loads(files["callers.json"])
        self.assertEqual((row["method"], row["status"]), (method, "restored"))
        self.assertGreater(row["added_before"] + row["added_after"], 0)
        self.assertIn(b"Restored 1 of 1", handoff(receipt, bundles))
        for private in (b"Hidden title", b"hidden label", b"private.R", b"test_that", b"expect_equal"):
            self.assertNotIn(private, handoff(receipt, bundles)+files["callers.json"]+json.dumps(receipt).encode())
        return row

    def test_real_scope_preserves_raw_tasks_in_both_directions(self):
        for a, b in ((PRIOR, TEST), (TEST, PRIOR)):
            row = self.confirmed(*run(a, b), "r-test-transition")
            self.assertEqual(row["base"]["blob_sha256"], sha256(a.encode()).hexdigest())
            self.assertEqual(row["head"]["blob_sha256"], sha256(b.encode()).hexdigest())
            self.assertEqual(row["added_after"], 3)
            self.assertTrue(row["whole_window"])
            self.assertEqual(row["base"]["frames"], ["test"])

    def test_local_function_body_and_extra_unrelated_test(self):
        for op in ("%||%", "%?%"):
            x = TEST.replace('test_that("Hidden title", {', 'example <- function(x) {').replace("})", "}")
            x += '\nother <- x ' + op + ' y\n'
            row = self.confirmed(*run('context("abc")\n\n'+x, x), "r-shared-frame")
            self.assertFalse(row["whole_window"])
            self.assertEqual(row["head"]["end"], 6)

    def test_real_pipe_tail_and_finding_retained(self):
        a = 'setup <- f()\n\n# Input\nx <- f()\n\n# Next\noutput <- x %>%\n step(1) %>%\n step(2) %>%\n step(3)\n'
        b = a.replace('# Next', 'if (nrow(x) == 0) {\n  skip("empty")\n}\n# Next')
        r, files = run(a, b)
        row = self.confirmed(r, files, "r-shared-frame")
        self.assertEqual(row["base"]["frames"], ["pipe"])
        self.assertEqual(row["observations"], 1)
        self.assertEqual(row["added_after"], 2)
        self.assertTrue({"review_findings", "resolve_context"} & set(r["next_actions"]))

    def test_recover_qualified_call_from_real_source(self):
        a = "dplyr::ifelse(\n  x,\n              1, 32\n)\n"
        b = a + "\n# note\nl$switch[1:3, ]\n"
        raw = diff(a, b).replace(b" @@\n", b" @@ dplyr::ifelse(\n")
        row = self.confirmed(*run(a, b, raw), "r-field-frame")
        self.assertEqual(row["added_before"], 1)
        self.assertEqual(row["base"]["frames"], ["call"])

    def test_literal_needs_real_quote_and_both_test_frames(self):
        prefix = 'test_that("alpha", {\n  a <- 1\n  b <- 2\n  c <- 3\n'
        old = '  expect_equal(a, c)\n})\n\n'
        extra = 'test_that("more", {\n  expect_equal(x, 2)\n})\n\n'
        tail = 'test_that("beta", {\n  out <- roc_proc_text(rd_roclet(), "\n    # text\n'
        end = '    skip("ignored")\n  ")\n})\n'.replace('"ignored"', "'ignored'")
        lines = [(" " + t) for t in old.splitlines()] + [("+" + t) for t in extra.splitlines()]
        lines += [" " + t for t in tail.splitlines()]
        raw = ('--- a/private.R\n+++ b/private.R\n@@ -5,6 +5,10 @@ test_that("alpha", {\n'
               + "\n".join(lines)+"\n").encode()
        before, after = prefix+old+tail+end, prefix+old+extra+tail+end
        # Keep the same edit alignment at repeated test terminators.
        full = ["--- a/private.R", "+++ b/private.R",
                f"@@ -1,{len(before.splitlines())} +1,{len(after.splitlines())} @@"]
        full.extend(" "+line for line in prefix.splitlines())
        full.extend(lines)
        full.extend(" "+line for line in end.splitlines())
        inputs = dict(primary=(raw, PAIR), whole=(("\n".join(full)+"\n").encode(), WHOLE))
        result = plan(inputs, blob_reader=lambda _: (before.encode(), after.encode()))
        row = self.confirmed(*result, "r-literal-frame")
        self.assertIn("literal", row["base"]["frames"])
        self.assertEqual(row["observations"], 0)

    def test_patch_alone_cannot_resolve(self):
        r, files = plan({"primary": (diff(PRIOR, TEST), None)},
                        blob_reader=lambda _: self.fail("Unexpected Git lookup"))
        self.assertNotIn("caller_replay", r)
        self.assertNotIn("callers.json", files["primary"])
        self.assertIn("check_callers", r["next_actions"])

    def test_unsupported_caller_never_cleared_by_quiet_whole_pass(self):
        raw = CALLER.read_bytes()
        full = raw.replace(b"@@ -20,6 +20,7 @@ fit <- function(\n",
                           b"@@ -1,25 +1,26 @@\n" + b" # context\n"*18 + b" fit <- invoke(\n")
        r, files = plan(dict(primary=(raw, PAIR), whole=(full, WHOLE)),
                        blob_reader=lambda _: self.fail("Unexpected Git lookup"))
        self.assertEqual(r["caller_replay"]["remaining"], 1)
        self.assertFalse(r["caller_replay"]["observations_and_callers_match"])
        self.assertEqual(json.loads(files["primary"]["callers.json"])[0]["status"], "open")
        self.assertIn("check_callers", r["next_actions"])

    def test_changed_or_incomplete_replay_cannot_clear_task(self):
        for extra in (dict(observations=[dict(file_index=1)]), dict(parsed_hunks=0),
                      dict(unverified_callers=1), dict(boundary_recovery=[{}])):
            with patch.object(context, "audit", side_effect=lambda *a, **kw: {**audit(*a, **kw), **extra}):
                result, _ = run(PRIOR, TEST)
            self.assertFalse(result["caller_replay"]["caller_checks_match"])
            self.assertIn("check_callers", result["next_actions"])

    def test_mismatched_blob_stops_instead_of_silently_using_whole(self):
        with self.assertRaisesRegex(VerificationError, "caller_source"):
            run(PRIOR, TEST, reader=lambda _: (PRIOR.encode(), TEST.replace("3)", "4)").encode()))

    def test_wrong_caller_or_unsafe_syntax_remains_open(self):
        for source in (TEST.replace("test_that", "other"), TEST.replace("test_that", "obj$test_that"),
                       TEST.replace("test_that", "invoke()")):
            with self.assertRaises(SyntaxError):
                context.Source(source.encode()).window(1, source.splitlines()[:3], "r-test-transition")
        with self.assertRaises(SyntaxError):
            context.Source(b"bad <- x %)% y\n")
        with self.assertRaises(SyntaxError):
            context.Source(b"f(1,\n}")

    def test_new_edit_in_padding_cannot_be_replayed(self):
        h, = parse(diff(PRIOR, TEST))
        full, = parse(diff(PRIOR, TEST, 50000))
        task, = context.callers(audit(diff(PRIOR, TEST)))
        full.added.add(5)
        with self.assertRaises(SyntaxError):
            context.restore(task, h, full, [context.Source(s.encode()) for s in (PRIOR, TEST)], [], None, {})

    def test_limits_are_conservative(self):
        for key in ("MAX_TASKS", "MAX_PADDING"):
            with patch.object(context, key, 0):
                result, _ = run(PRIOR, TEST)
            self.assertEqual(result["caller_replay"]["remaining"], 1)
            self.assertIn("check_callers", result["next_actions"])

    def test_multi_file_indices_and_partial_resolution(self):
        p = diff(PRIOR, TEST)+diff(PRIOR, TEST, name="two.R")
        w = diff(PRIOR, TEST, 50000)+diff(PRIOR, TEST, 50000, "two.R")
        with patch.object(context, "MAX_TASKS", 1):
            r, files = plan(dict(primary=(p, PAIR), whole=(w, WHOLE)),
                            blob_reader=lambda _: (PRIOR.encode(), TEST.encode()))
        rows = json.loads(files["primary"]["callers.json"])
        self.assertEqual([(x["file_index"], x["hunk_index"], x["status"]) for x in rows],
                         [(1, 1, "restored"), (2, 2, "open")])
        self.assertFalse(r["caller_replay"]["observations_and_callers_match"])
        self.assertEqual(set(r["next_actions"]), {"review_restored_context", "check_callers"})

    def test_blob_reader_refuses_unpinned_or_relative_names(self):
        with patch("biostat_audit.repository._git") as run_git:
            for revision, name in (("HEAD", NAME), ("a"*40, "../x"), ("a"*40, "/a"), ("a"*40, "x\n")):
                with self.assertRaises(ValueError):
                    committed_blob(".", revision, name)
            run_git.assert_not_called()

    def test_source_or_policy_drift_cannot_clear_hidden_caller(self):
        def different_policy(*args, **kwargs):
            return {**audit(*args, **kwargs), "policy_sha256": "a"*64}

        with patch.object(context, "audit", side_effect=different_policy):
            r, _ = run(PRIOR, TEST)
            self.assertEqual(r["caller_replay"]["remaining"], 1)
        with patch("biostat_audit.verify.diff_commits", side_effect=[
                (diff(PRIOR, TEST), PAIR), (diff(PRIOR, TEST, 50000), WHOLE)]), \
                patch("biostat_audit.verify.committed_blob", return_value=b"different\n"), \
                tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/"new"
            r, code = execute(["--repo", tmp, "--base", "HEAD~1", "--out", str(target)])
            self.assertEqual((code, r["code"]), (2, "caller_source"))
            self.assertFalse(target.exists())

    def test_v2_before_replay_is_preserved(self):
        inputs = dict(primary=(diff(PRIOR, TEST), PAIR), whole=(diff(PRIOR, TEST, 50000), WHOLE))
        from biostat_audit.verification import encoded, save
        original, files = plan(inputs)
        with tempfile.TemporaryDirectory() as tmp, \
                patch("biostat_audit.verify.diff_commits", side_effect=list(inputs.values())), \
                patch("biostat_audit.verify.committed_blob", side_effect=[PRIOR.encode(), TEST.encode()]):
            path, new = Path(tmp)/"old", Path(tmp)/"new"
            save(path, original, files)
            r, code = execute(["--repo", tmp, "--base", "HEAD~1", "--check", str(path),
                               "--receipt-sha256", sha256(encoded(original)).hexdigest(), "--repair-to", str(new)])
            self.assertEqual((code, r["code"]), (2, "previous_caller_format"))
            self.assertEqual((path/"receipt.json").read_bytes(), encoded(original))
            self.assertFalse(new.exists())

    def test_real_git_cli_action_rebuild_and_manifests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root/"project"
            repo.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith(("BSA_", "GIT_"))}
            env.update(GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                       GIT_AUTHOR_EMAIL="fixture@example.invalid", GIT_COMMITTER_EMAIL="fixture@example.invalid",
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, BSA_BASE="HEAD~1",
                       GITHUB_WORKSPACE=str(repo), RUNNER_TEMP=tmp, GITHUB_OUTPUT=str(root/"outputs"),
                       GITHUB_STEP_SUMMARY=str(root/"summary"), BSA_GATE="true")

            def git(*args):
                subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, timeout=10)

            git("init", "-q", "--template=")
            src = repo/NAME
            for data in (PRIOR, TEST):
                src.write_text(data)
                git("add", "--", NAME)
                git("commit", "-q", "-m", "Synthetic revision")
            src.write_text("private uncommitted data")
            action = subprocess.run([sys.executable, "-I", "-B", ROOT/"verify/runner.py"],
                                    env=env, cwd=repo, capture_output=True, timeout=30)
            self.assertEqual(action.returncode, 1, action.stdout)
            outputs = dict(line.split("=", 1) for line in (root/"outputs").read_text().splitlines())
            self.assertEqual(outputs["observations-and-callers-match"], "false")
            self.assertEqual(outputs["match-after-caller-replay"], "true")
            self.assertEqual(outputs["callers-restored"], "1")
            self.assertNotIn(NAME, (root/"summary").read_text())
            target = Path(outputs["review-dir"])
            file = target/"primary/callers.json"
            original = file.read_bytes()
            file.write_bytes(b"[]")
            args = ["--repo", str(repo), "--base", "HEAD~1", "--check", str(target),
                    "--receipt-sha256", outputs["receipt-sha256"]]
            result, code = execute(args)
            self.assertEqual((code, result["original_differences"]), (2, ["primary/callers.json"]))
            repaired, code = execute(args + ["--repair-to", str(root/"copy")])
            self.assertEqual((code, repaired["operation"]), (1, "rebuilt"))
            args[5] = str(root/"copy")
            self.assertEqual(execute(args)[0]["operation"], "verified")
            self.assertEqual((root/"copy/primary/callers.json").read_bytes(), original)
            self.assertEqual(file.read_bytes(), b"[]")
            self.assertEqual(src.read_text(), "private uncommitted data")
