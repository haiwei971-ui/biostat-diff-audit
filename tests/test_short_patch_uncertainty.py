"""Synthetic controls for uncertainty and provenance in short R patches."""
import unittest

from biostat_audit import audit, r_options
from biostat_audit.r_peers import words
from evaluation.blind1000 import snapshot
from evaluation.paired14 import compare, summary
from evaluation.verify_evidence import POLICY, STRICT
from tests.test_cut_recovery import hunks
from tests.test_r_edges import patch


class PairedInputs(unittest.TestCase):
    def test_layout_is_not_path_resolution(self):
        old = 'system.file(\n  "tables", "data.csv",\n  package = "sample", mustWork = TRUE\n) |>\n  utils::read.csv()'
        new = old.replace(', "data.csv"', ',\n  "data.csv"')
        for strict in (True, False):
            self.assertEqual(audit(patch(old, new, 1), strict_context=strict)["observations"], [])
            for changed in (new.replace("data.csv", "other.csv"), new.replace("|>", "%>%"),
                            new.replace("TRUE", "FALSE"), new.replace("read.csv()", "read.csv(na.strings = x)")):
                row, = audit(patch(old, changed, 1), strict_context=strict)["observations"]
                self.assertEqual((row["rule"], row["status"], row["new_line"]), ("BSA-09", "needs_context", 6))
                self.assertNotIn("data.csv", str(row))
        a, b = (s.replace('"tables"', "unverified()") for s in (old, new))
        self.assertEqual(audit(patch(a, b, 1))["status"], "needs_context")

    def test_multiple_dynamic_reads_keep_uncertain_locations(self):
        def edit(name):
            inp = f'{name}() %>%\n  utils::read.csv() %>%\n  transform()'
            return inp, inp.replace("%>%", "|>"), ""
        rows = audit(hunks(edit("a"), edit("b")))["observations"]
        self.assertEqual([(v["old_line"], v["new_line"], v["status"]) for v in rows],
                         [(None, 21, "needs_context"), (None, 29, "needs_context")])

    def test_moved_dynamic_skip_remains_unverified(self):
        guard = 'testthat::skip_if_not(\n  ready(),\n  "message"\n)'
        left = ("a()\n"+guard, "a()\nwork(\n)", "")
        right = ("b()", "b()\n"+guard, "")
        row, = audit(hunks(left, right))["observations"]
        self.assertEqual((row["rule"], row["old_line"], row["status"]), ("BSA-01", 21, "needs_context"))
        for source in (hunks(left, left, right), hunks(left, ("b()", right[1].replace("ready", "other"), ""))):
            row, = audit(source)["observations"]
            self.assertIsNone(row["old_line"])

    def test_incomplete_functions_keep_coverage_open(self):
        valid = "build <- function(a,\n  label = NA_character_) {\n  run()\n}"
        broken = valid.replace("_) {", "_ {")
        for a,b,lines in [(valid, broken, (None, 2)), (broken, valid, (2, None))]:
            for strict in (True, False):
                result = audit(patch(a,b,1),strict_context=strict)
                self.assertEqual((result["parsed_hunks"],result["status"]), (0, "needs_context"))
                row, = result["observations"]
                self.assertEqual((row["old_line"],row["new_line"]), lines)
                self.assertIn("closing parenthesis",row["summary"])
        block = valid.replace("NA_character_", '{ paste(")") }')
        self.assertEqual(audit(patch(valid, block, 1))["status"], "no_signal")

    def test_sampling_branch_requires_unchanged_default_and_matching_inputs(self):
        default = 'c("a", "b") |> sample_fct(n, prob = c(.3, .7))'
        old = "group = " + default + ","
        new = ("group = if (is.null(values) && is.null(weights)) { " + default +
               " } else { sample(values, n, prob = weights, replace = TRUE) },")
        self.assertTrue(r_options.sample_branch(words(old), words(new)))
        for changed in (new.replace(".3", ".2"), new.replace("TRUE","FALSE"),
                        new.replace("prob = weights","prob = more"), new+" skip()"):
            self.assertFalse(r_options.sample_branch(words(old),words(changed)))

    def test_manual_options_preserve_their_lines_and_reject_other_edits(self):
        old = '  "fit",\n  "predict",\n  "plot",\n  "check"),\n  seed = 42,\n  ...) {'
        new = old.replace('  "plot"', '  "run",\n  "plot"')
        result = audit(hunks((old, new, "train <-")))
        task, = snapshot(result)["pending"]
        self.assertEqual((task["evidence"],task["old_line"],task["new_line"]), ("method-choice",None,22))
        self.assertTrue(task["unverified_scope"])
        self.assertFalse(task["caller_verified"])
        for changed in (new.replace("42", "57"), new.replace('"run"', '"check"'), new.replace('"run"', 'skip()')):
            self.assertNotIn("method-choice", str(audit(hunks((old, changed, "train <-")))))

    def test_named_tasks_cover_only_the_documented_changes(self):
        draw = 'sprintf("%s, %s", width * 20, height * 20),'
        rows = [
            ("column-names", "datatable.old.matrix.autoname = TRUE", "datatable.old.matrix.autoname = FALSE",
             "datatable.a = TRUE, datatable.b = FALSE, options(x)"),
            ("removed-step", 'todo("review"),', "", 'todo("one"), todo("two"),'),
            ("keyed-default", "", "colour = fpstruct(nrow = nrow, keys = keys, default = colour),",
             "x = fpstruct(), y = fpstruct(),"),
            ("display-scale", draw, draw.replace("20", "20 * 12"), "label,"),
        ]
        for name, left, right, prefix in rows:
            x,y = words(left),words(right)
            def option(change):
                return r_options.local_option(x,change,"build <- function(",words(prefix)+x,words(prefix)+change)
            self.assertEqual(option(y),name)
            self.assertIsNone(option(y+words("skip()")))

    def test_matching_positional_tail_needs_visible_formals(self):
        before = "  a,\n  b,\n  c,\n  last\n)\n}\n}"
        after = before.replace("last", "last,\n  new_arg,\n  flag")
        site = (before,after,"build <- function(")
        def formals(body):
            return body.replace(")\n}\n}", ") {\n  run()\n  check()")
        peer = (formals(before),formals(after),"receiver <- function(")
        self.assertIn("positional-tail",str(audit(hunks(site, peer))))
        changed = (peer[0], peer[1].replace("flag","different"),peer[2])
        self.assertNotIn("positional-tail",str(audit(hunks(site, changed))))

    def test_removed_field_needs_method_and_private_slot(self):
        from types import SimpleNamespace
        title = "Fit <- R6Class("
        parts = [SimpleNamespace(matches=[], hunk=SimpleNamespace(heading=title)) for _ in range(3)]
        edits = [(words("param = NULL,"), []), ([],words("param = function() { private$.param },")),
                 ([],words(".param = NULL,"))]
        self.assertEqual(r_options.linked_option(0,parts,edits), ("field-access", (1,2)))
        edits[-1] = ([],words(".unrelated = NULL,"))
        self.assertIsNone(r_options.linked_option(0,parts,edits))

    def test_session_forwarding_needs_a_peer(self):
        before = ("   ui = setup,\n   render = function(shinysession, name, ...) {\n"
                  "     domain = setup(session = shinysession)\n     clean(name)\n     work()\n   },\n   args = out,")
        after = before.replace("clean(name)", "clean(name, shinysession)")
        site = (before, after, "render = function(")
        peer = "clean = function(name) {\n  clear()\n}"
        supporting = (peer, peer.replace("name)", "name, session)"), "wrapper <- function() {")
        self.assertNotIn("session-forwarding", str(audit(hunks(site))))
        result = audit(hunks(site, supporting))
        task, = snapshot(result)["pending"]
        self.assertEqual((task["evidence"], task["supporting_hunks"]), ("session-forwarding", [2]))

    def test_lock_and_incomplete_replays(self):
        sample = patch("run()", "check()", 1)
        for strict, expected in ((True, STRICT), (False, POLICY)):
            self.assertEqual(audit(sample, preset="cdisc",strict_context=strict)["policy_sha256"], expected)
        with self.assertRaises(ValueError):
            compare([], [])
        with self.assertRaises(ValueError):
            summary([], [])
