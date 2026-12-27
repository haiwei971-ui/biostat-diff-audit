"""Independent examples for paired R transitions and their manual review trail."""
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from evaluation.blind1000 import snapshot
from evaluation.regression1000 import paired, summary
from tests.test_cut_recovery import hunks
from tests.test_r_edges import patch


def edits(report):
    return [(d["rule"], d["status"], d["old_line"], d["new_line"]) for d in report["observations"]]


class Structural(unittest.TestCase):
    def test_directory_suite(self):
        body = '})\n\ntest_with_dir("temp", {\n  skip_on_ci()\n  fetch()\n  validate()'
        for guard, rule in [('skip("pending")', 'BSA-01'), ('skip_on_cran()', 'BSA-02')]:
            raw = patch(body, body.replace("  skip", "  "+guard+"\n  skip"))
            result = audit(raw)
            self.assertEqual(edits(result), [(rule, "review", None, 53)])
            self.assertEqual(audit(raw, strict_context=True)["parsed_hunks"], 0)
            self.assertEqual(snapshot(result)["caller_checks"], 1)
            self.assertNotIn("pending\"", markdown(result))
        for guard in ("skip_on_cran(", "foreign::skip_on_ci()", "skip_if_not_installed(pkg)", "skip(]"):
            raw = patch(body, body.replace("  skip", "  "+guard+"\n  skip"))
            self.assertEqual(audit(raw)["parsed_hunks"], 0)

    def test_append_guards_before_test(self):
        body = '\n  expect_true(ok)\n})'
        more = '\nskip_if_not_installed("db")\nskip_on_ci()\ntest_that("query", {\n  query()\n})'
        result = audit(patch(body, body+more))
        self.assertEqual(edits(result), [("BSA-02","review",None,53), ("BSA-02","review",None,54)])
        self.assertEqual(result["unverified_callers"], 1)
        for bad in (more[:-1], more.replace("test_that", "foreign::test_that"),
                    more.replace('"query"', 'title()'), more.replace('query()', 'query(]')):
            self.assertEqual(audit(patch(body, body+bad))["parsed_hunks"], 0)

    def test_repeated_predicates_are_not_unique(self):
        a = 'head()\nsubset(d, live == 1)\ntail()'
        change = a, a.replace("== 1", "== TRUE"), ""
        self.assertEqual(audit(hunks(change))["status"], "review")
        out = audit(hunks(change,change))
        self.assertEqual(edits(out), [("BSA-11","needs_context",None,21),
                                      ("BSA-11","needs_context",None,29)])
        other = tuple(s.replace("subset(d,", "subset(e,") for s in change)
        self.assertEqual([o[1] for o in edits(audit(hunks(change,other)))], ["review","review"])

    def test_repeated_seed_under_unfinished_condition(self):
        title = 'if (available("tracker") &&'
        a = '  # start\n  set.seed(8)\n\n  set.seed(8)\n  code()\n  end()'
        b = a.replace('\n  set.seed(8)\n  code()', '\n  code()')
        out = audit(hunks((a,b,title)))
        self.assertEqual(edits(out), [("BSA-07","needs_context",23,None)])
        self.assertEqual(out["recovered_hunks"], 0)
        self.assertEqual(snapshot(out)["caller_checks"], 1)
        self.assertIn("Unverified callers", markdown(out))
        self.assertEqual(audit(hunks((a,b,"setup <- function() {")))["status"], "review")
        self.assertEqual(audit(hunks((a,b,"if (broken] &&")))["status"], "review")
        self.assertEqual(audit(hunks((a.replace("8)", "7)", 1),b,title)))["status"], "review")

    def test_renamed_rng_scope_in_following_hunk(self):
        title = '  done()\n})\n\ntest_that("old", {\n\n  saved <- .Random.seed\n  clean()'
        start = title, title.replace('"old"', '"new"'), 'test_that("earlier", {'
        shared = '    draw()\n  }\n\n'
        left = shared+'  set.seed(11)\n  sample(x)\n  set.seed(11)\n  sample(y)\n})'
        right = shared+('  for (method in methods) {\n    set.seed(11)\n    sample(x)\n'
                        '    set.seed(11)\n    sample(y)\n  }\n})\n\n'
                        'test_that("another", {\n  skip_on_ci()\n  run()\n})')
        raw = hunks(start,(left,right,'test_that("old", {'))
        out = audit(raw)
        self.assertEqual([d[:2] for d in edits(out)], [("BSA-02","review"), ("BSA-07","review"),
                                                      ("BSA-07","review")])
        self.assertEqual([d[2] for d in edits(out)[1:]], [35,37])
        self.assertIn("seed placement", markdown(out))
        self.assertEqual(out["boundary_recovery"][-1]["supporting_hunks"], [1])
        mismatch = audit(raw.replace(b'@@ test_that("old"', b'@@ test_that("different"'))
        self.assertNotIn("r-seed-scope", str(mismatch["boundary_recovery"]))

    def test_parallel_rng_and_print_settings_keep_manual_checks(self):
        old = "    fit = m,\n    value = a,\n    args = b,\n    opt = TRUE,\n    x = 1,\n    y = 2)"
        new = old.replace("    opt", "    .options.future = list(seed = TRUE),\n    opt")
        raw = hunks((old,new,"fit <- function("))
        out = audit(raw)
        self.assertEqual(out["unverified_callers"], 1)
        task, = snapshot(out)["pending"]
        self.assertEqual((task["new_line"],task["unverified_scope"]),(23,True))
        self.assertIn("RNG streams", task["qc_check"])
        self.assertNotIn("parallel-stream",str(audit(raw.replace(b"seed = TRUE",b"seed = flag"))))
        settings = "a = TRUE,\nb = TRUE,\nopt.digits = TRUE,\npval.digits = 2L,\nc = 1,\nd = 2,\ne = 3,"
        raw = hunks((settings,settings.replace("2L","3L"),"prefs = list("))
        self.assertIn("printed-digits", str(snapshot(audit(raw))["pending"]))
        self.assertNotIn("printed-digits", str(audit(raw.replace(b"3L",b"unknown"))))

    def test_linked_method_requires_both_ends(self):
        a = '    m = NULL,\n    n = NULL,\n    q = NULL\n  ) {\n    build(\n      self,\n      config,'
        b = '      m,\n      n,\n      q\n    )\n  },\n\n  more = function(\n    name,'
        title = 'sample <- R6Class('
        first = a, a.replace(") {", ")"), title
        last = b, b.replace(")\n  },", "),"), title
        for x, y in ((first, last), ((first[1],a,title), (last[1],b,title))):
            out = audit(hunks(x,y))
            self.assertEqual(out["parsed_hunks"], 2)
            self.assertEqual(out["unverified_callers"], 2)
            self.assertEqual([e["supporting_hunks"] for e in out["boundary_recovery"]], [[2], [1]])
            self.assertEqual(out["observations"], [])
            self.assertEqual(snapshot(out)["caller_checks"], 2)
        for raw in (hunks(first), hunks(last), hunks(first,(*last[:2],"other(")),
                    hunks(first,last).replace(b"+    ),", b"+    ), skip(),")):
            self.assertEqual(audit(raw)["parsed_hunks"], 0)

    def test_linked_deferred_evaluation(self):
        a = '  v <- NULL\n  # defer\n  # here\n  v %<~%\n    format_result(\n      data,\n      opt,'
        b = '      arg,\n      x = 1\n    )\n  next_step()\n\n  force(v)'
        title = "notify <- function("
        start = a, a.replace("v %<~%", 'delayedAssign(\n    "v",'), title
        end = b, b.replace("  next_step()", "  )\n  next_step()"), title
        passed = audit(hunks(start,end))
        self.assertEqual([p["method"] for p in passed["boundary_recovery"]], ["r-delay-wrapper"]*2)
        self.assertEqual(audit(hunks(start,end).replace(b'"v"',b'"w"'))["parsed_hunks"],0)
        self.assertEqual(audit(hunks(start))["parsed_hunks"],0)

    def test_rule_call_stays_open(self):
        a = 'x()\ny()\nz()\nmean(\n  score,\n  na.rm = FALSE,\n  # size\n  # note\n  # end'
        self.assertEqual(audit(patch(a,a.replace("FALSE","TRUE")))["parsed_hunks"],0)
        bad = 'top()\nstart()\nrun()\nmodel <- function(x, y {\n  init()\n  eval()\n  check()'
        self.assertEqual(audit(patch(bad,bad.replace("y {","y) {")))["parsed_hunks"],0)

    def test_symmetric_complete_string_remains_opaque(self):
        old = 'head()\nsettings <- options(\n  flag = FALSE,\n  source = "fn(x) {\n    skip_on_ci()\n    set.seed(1)\n  }",'
        raw = patch(old,old.replace("source =","code ="))
        result = audit(raw)
        self.assertEqual(result["parsed_hunks"],1)
        self.assertEqual(result["observations"],[])
        self.assertEqual(result["unverified_callers"],1)
        self.assertNotIn("skip_on_ci",str(sarif(result)))
        self.assertEqual(audit(raw.replace(b'+  code = "',b'+  code = '))["parsed_hunks"],0)

    def test_forwarded_name_needs_a_unique_empty_default(self):
        a = "  a = NULL,\n  b = NULL,\n  path = NULL,\n  keep = TRUE,\n  flag = TRUE,\n  view = NULL) {\n  start()"
        b = a.replace("path = NULL,", "path = NULL, token = NULL,")
        x = "    a = a,\n    b = b,\n    x = x,\n    c = c,\n    z = z,\n    flag = flag)"
        y = x.replace("    c =", "    token = token,\n    c =")
        title = "format_data <- function("
        arg = x, y, title
        decl = a, b, title
        task, = snapshot(audit(hunks(decl,arg)))["pending"]
        self.assertEqual(task["supporting_hunks"], [1])
        self.assertEqual((task["unverified_scope"],task["new_line"]),(True,35))
        for bad in (hunks(arg), hunks(decl,decl,arg),
                    hunks((a,b.replace("token = NULL","token = choices"),title),arg)):
            self.assertEqual(audit(bad)["observations"][-1]["rule"], "scope")

    def test_no_fabricated_scope_credit(self):
        scope = dict(rule="scope", status="needs_context", old_line=None, new_line=13)
        empty = dict(observations=[], pending=[])
        prior = dict(id="one", original=dict(observations=[scope]), expanded=empty)
        current = dict(id="one", original=empty, expanded=empty)
        with self.assertRaises(ValueError):
            paired([prior],[current],"original")
        check = dict(unverified_scope=True, qc_check="Verify", old_line=None, new_line=13)
        current["original"] = dict(observations=[],pending=[check])
        self.assertEqual(paired([prior],[current],"original")["transferred_scope"],1)
        with self.assertRaises(ValueError):
            summary([], [])
