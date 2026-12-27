"""Invented, paired controls. No repository, patch digest or case ID is required."""
import difflib
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from evaluation.regression500 import manual_comparison
from tests.test_r_edges import patch


def hunks(*edits):
    before, after = 20, 20
    result = ["--- a/example.R\n", "+++ b/example.R\n"]
    for old, new, title in edits:
        a, b = [(s+"\n").splitlines(True) for s in (old,new)]
        diff = list(difflib.unified_diff(a,b,n=100))
        result.append(f"@@ -{before},{len(a)} +{after},{len(b)} @@ {title}\n")
        result.extend(diff[3:])
        before += len(a)+5
        after += len(b)+5
    return "".join(result).encode()


def vector():
    title = 'describe("example", {'
    setup = "    init()\n    actual <- render()\n    check(actual)\n"
    values = '        "a",\n        "",\n        "b",'
    one = setup+"    testthat::expect_identical(\n      actual,\n      c(\n"+values
    two = setup+"    if (available()) {\n      expected <- c(\n"+values
    end = '        "",\n        sprintf("image")\n      )\n'
    next_case = '  })\n\n  it("another case", {'
    three = end+"    )\n"+next_case
    four = end+'''    } else {
      expected <- c("fallback", sprintf("image"))
    }
    testthat::expect_identical(actual, expected)
'''+next_case
    return [(one,two,title),(three,four,title)]


class CutRecovery(unittest.TestCase):
    def test_split_assertion_requires_both_matching_halves(self):
        a,b = vector()
        raw = hunks(a,b)
        out = audit(raw)
        self.assertEqual((out["parsed_hunks"],out["unverified_callers"]), (2,2))
        self.assertEqual([t["supporting_hunks"] for t in out["boundary_recovery"]], [[2],[1]])
        self.assertEqual(audit(raw,strict_context=True)["parsed_hunks"],0)
        for bad in (hunks(a), hunks(b), hunks(a,(*b[:2],"other")),
                    raw.replace(b"actual, expected", b"actual, unrelated"),
                    raw.replace(b'c("fallback"', b'c(skip()'),
                    raw.replace(b"+33,", b"+34,")):
            with self.subTest(bad=bad[-90:]):
                self.assertNotEqual(raw,bad)
                self.assertEqual(audit(bad)["parsed_hunks"],0)

    def test_warning_migration_and_partial_literal(self):
        old = '  # type\n\n  if (has(x)) {\n    rlang::warn(\n      c(\n        "one",\n        "two"'
        new = old.replace("rlang::warn","cli::cli_warn")
        self.assertEqual(audit(patch(old,new))["parsed_hunks"],1)
        for bad in (new[:-1],new.replace("cli_warn","skip"),new.replace("cli_warn","other")):
            self.assertEqual(audit(patch(old,bad))["parsed_hunks"],0)

    def test_script_edge_keeps_literal_opaque(self):
        old = '''    locate = function(node) {
      check(node)
      if (ready(node)) {
        query(self$doc$root, node)
      } else {
        script <- glue::glue("
          (function() {{'''
        new = old.replace("$root,", "$root(),")
        out = audit(patch(old,new))
        self.assertEqual((out["parsed_hunks"],out["observations"]), (1,[]))
        self.assertEqual(audit(patch(old,new.replace("query(","skip(")))["parsed_hunks"],0)
        self.assertEqual(audit(patch(old,new.replace("{{","{{ skip()")))["parsed_hunks"],0)

    def test_class_member_append_requires_structure(self):
        title = 'Example = R6Class("Example",'
        old = "      out = run()\n      check(out)\n      out\n    }\n  )\n)"
        new = old.replace("    }\n","    },\n    value = function(x) {\n      self$score + x\n    }\n")
        raw = hunks((old,new,title))
        self.assertEqual(audit(raw)["parsed_hunks"],1)
        for bad in (raw.replace(b"+      self$score + x", b"+      self$score +"),
                    raw.replace(b"+    value = function(x)", b"+    value = function(x,x)"),
                    raw.replace(b"self$score + x", b"skip_on_ci()")):
            self.assertTrue(audit(bad)["observations"])

    def test_trailing_definition_closure(self):
        old = "  )\n  names(x) <- labels\n  x\n}"
        new = old+"\n\ncache <- local({\n  key <- NULL\n  function() key\n})"
        self.assertEqual(audit(patch(old,new))["parsed_hunks"],1)
        self.assertEqual(audit(patch(old,new[:-1]))["parsed_hunks"],0)
        self.assertTrue(audit(patch(old,new+"\nunknown()"))["observations"])

    def test_assertion_kind_keeps_tolerance_check(self):
        old = "\n  x <- make()\n\n  expect_identical(\n    get(x),\n    seq(\n      start(x),"
        new = old.replace("expect_identical", "expect_equal")
        rep = audit(patch(old,new))
        self.assertEqual(rep["unverified_callers"],1)
        self.assertIn("effective tolerance",markdown(rep))
        self.assertTrue(audit(patch(old,new.replace("get(x)", "get(other)")))["observations"])

    def test_multiple_unresolved_writes_never_guess_old_line(self):
        context = "  prepare()\n  a()\n  b()\n"
        ending = "  finish()\n  end()\n  done()"
        first = context+ending
        second = context+"  writeLines(x, path)\n"+ending
        third = second.replace("x, path","y, alt")
        raw = hunks((first,second,"f"),(second,third,"g"))
        obs = audit(raw)["observations"]
        self.assertEqual([(o["rule"],o["old_line"]) for o in obs],[("BSA-10",None)]*2)
        self.assertTrue(all(o["summary"] == "Several possible call matches" for o in obs))
        protected = audit(raw.replace(b"+  writeLines(y, alt)", b'+  writeLines(y, "inputs/x.txt")'))
        self.assertTrue(any(o["status"]=="review" for o in protected["observations"]))

    def test_scope_tasks_are_visible_and_not_generic(self):
        old = '    dm_domain = d$dm,\n    tgt_var = "FLAG",\n    ref_var = "DATE",\n    baseline_visits = c("A")\n  )\n  out\n}'
        new = old.replace('c("A")','c("A"),\n    baseline_timepoints = c("private")')
        rep = audit(patch(old,new))
        entry, = rep["boundary_recovery"]
        self.assertEqual((rep["unverified_callers"],entry["unverified_scope"],entry["caller_verified"]),(1,True,False))
        self.assertIn(entry["qc_check"],markdown(rep))
        props = sarif(rep)["runs"][0]["properties"]
        self.assertEqual(props["unverified_callers"],1)
        self.assertIn(entry,props["boundary_recovery"])
        self.assertNotIn("private",json.dumps([rep,props,markdown(rep)]))
        for bad in (new.replace("baseline_timepoints","tolerance"),
                    new.replace('c("private")',"f(x)"),new.replace('c("private")',"mean(x, na.rm=TRUE)")):
            self.assertTrue(audit(patch(old,bad))["needs_context"])

    def test_acknowledge_only_matching_forwarded_options(self):
        decl = "    width = NULL,\n    height = NULL,\n    size = NULL,\n    pad = NULL\n) {\n  prep()\n  begin()"
        new = decl.replace("pad = NULL","pad = NULL,\n    fillable = FALSE")
        args = "    width = width,\n    color = col,\n    options = opts,\n    attrs = keys,\n    data = d\n  )"
        changed = args.replace("attrs = keys","fillable = fillable,\n    attrs = keys")
        title = "build <- function("
        raw = hunks((decl,new,title),(args,changed,title))
        out = audit(raw)
        self.assertEqual(out["boundary_recovery"][-1].get("supporting_hunks"),[1])
        for bad in (hunks((decl,new,title),(args,changed,"another <- function(")),
                    hunks((args,changed,title)), raw.replace(b"fillable = FALSE",b"other = FALSE")):
            self.assertTrue(audit(bad)["needs_context"])

    def test_scope_aware_comparison_includes_quiet_patches(self):
        yes = {"observations":[], "caller_checks":1}
        no = {"observations":[], "caller_checks":0}
        rows = [{"original":yes,"assisted":yes,"expanded":no}]
        pending = [[{"unverified_scope":True}]]
        checks = {"original":pending, "assisted":pending, "expanded":[[]]}
        stats = manual_comparison(rows,checks)
        for m in ("original","assisted"):
            self.assertEqual(stats[m]["observations_and_checks_equal"],0)
            self.assertEqual(stats[m]["active_with_checks"],1)
        with self.assertRaises(ValueError):
            manual_comparison(rows,{**checks,"assisted":[[]]})

    def test_added_example_does_not_hide_protected_write(self):
        old = '      previous(x)\n    )\n  })\n})'
        new = old[:-2]+'  it("extra", {\n    writeLines(x, "inputs/change.txt")\n  })\n})'
        result = audit(patch(old,new))
        self.assertEqual([(r["rule"],r["status"],r["new_line"]) for r in result["observations"]],
                         [("BSA-10","review",54)])

    def test_switch_fallthrough_rejects_duplicates(self):
        old = '    `for` = ,\n    `if` = "control",\n    `(` = ,\n    `{` = "group",\n    `[` = ,\n    `[[` = "index",'
        new = old.replace('`{` =', '`{{` = ,\n    `{` =')
        self.assertEqual(audit(patch(old,new))["parsed_hunks"],1)
        for bad in (new.replace('`{{`','`{`'),new.replace('`{{` = ,','`{{` = x <- ,')):
            self.assertEqual(audit(patch(old,bad))["parsed_hunks"],0)

    def test_literal_registry_checks_for_collisions(self):
        old = '  "SITE", "TRT",\n  "A", "B",\n  "C", "D",\n  "E", "F"\n))'
        new = old.replace('"F"', '"F",\n  "G", "H"')
        title = "utils::globalVariables(c("
        raw = hunks((old,new,title))
        self.assertEqual(audit(raw)["unverified_callers"],1)
        for bad in (hunks((old,new,"unknown(c(")),raw.replace(b'"G"',b'"A"')):
            self.assertTrue(audit(bad)["needs_context"])

    def test_schema_is_opaque_if_default_or_end_is_missing(self):
        before = """    a = p_dbl(default = 1),
    b = p_dbl(default = 2),
    c = p_int(default = 3),
    d = p_int(default = 4),
    e = p_int(default = 5)
  )
  super$initialize("""
        after = before.replace("d = p_int(default = 4)", "d = p_int(default = 6)")
        def check(body):
            return audit(hunks((before,body,'Class = R6Class("Example",')))
        self.assertTrue(check(after.replace("= 6)", "= )"))["needs_context"])
        self.assertTrue(check(after.replace("= 6)", "= 6"))["needs_context"])
