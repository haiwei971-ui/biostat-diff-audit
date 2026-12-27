"""Synthetic malformed edits, independent peer evidence and human work preservation."""
import unittest

from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from evaluation.paired14 import checked_snapshot, preserve
from tests.test_r_edges import patch
from tests.test_cut_recovery import hunks
from biostat_audit import audit

def routes():
    a = '''   one = function() {
      GET(server, opts, "/counts")
    },
    two = function() {
      GET(server, opts, "/users/self")
    },
    keep = TRUE,'''
    # Supply a clipped member list, with context at both edges.
    a = '    # entries\n\n    # routes\n' + a + '\n    # records'
    b = a.replace('"/counts"', 'route("counts")').replace('"/users/self"','route("users", "self")')
    old = 'start()'
    new = old+'\nroute <- function(...) {\n  paste("", ..., sep = "/")\n}'
    return (a, b, "connect <- function(server, opts) {"), (old,new,"")

def flags():
    a = '''    # field
    # name
    # default
    enable = function(active = interactive()) {
      private$active <- isTRUE(active)
    },
    enabled = function() {
      private$active %||% initial()
    },
    # next
    # end'''
    b = a.replace("interactive()", "TRUE").replace("initial()", "TRUE")
    old = "initial <- function() {\n  interactive()\n}\nmain()"
    return (a,b,"App <- R6Class("), (old,"main()","")

def split():
    # The shared final brace now closes the second function.
    return b"""--- a/example.R
+++ b/example.R
@@ -20,1 +20,2 @@
 work()
+notify(a, b)
@@ -26,5 +27,12 @@ calculate <- function(a, b) {
   length(a) == 1,
   a > 0
 )
-a / (1 + b)
+x <- a / (1 + b)
+message("ok")
+x
+}
+
+notify <- function(a, b) {
+  print(a)
+  print(b)
 }
"""


class Evidence(unittest.TestCase):
    def check(self, raw, tag, lines, peer):
        report = audit(raw)
        self.assertEqual(report["observations"], [])
        self.assertTrue(report["attention_required"])
        self.assertEqual(report["unverified_callers"], 1)
        task, = checked_snapshot(report)["pending"]
        self.assertEqual(task["evidence"], tag)
        self.assertTrue(task["unverified_scope"])
        self.assertFalse(task["caller_verified"])
        self.assertEqual((task["old_line"], task["new_line"]), lines)
        self.assertEqual(task["supporting_hunks"], [peer])
        self.assertIn(task["qc_check"], markdown(report))
        for which, n in zip(("old", "new"), lines):
            self.assertIn(f"{which} line {n}", markdown(report))
        self.assertNotIn("notify(", str(sarif(report)))

    def test_repeated_routes_must_preserve_segments_and_share_a_definition(self):
        edits = routes()
        data = hunks(*edits)
        self.check(data,"route-builder",(24,24),2)
        for bad in (hunks(edits[0]), hunks(*edits,edits[1]), data.replace(b'"self"',b'"other"'),
                    data.replace(b'"/")', b'"-")'), data.replace(b"route(",b"other(",1)):
            self.assertNotIn("route-builder", str(audit(bad)))
            self.assertTrue(audit(bad)["attention_required"])

    def test_no_transfer_with_a_real_rule_change(self):
        (a, b, title), helper = routes()
        raw = hunks((a,b.replace("      GET(server", "      skip()\n      GET(server",1),title),helper)
        out = audit(raw)
        self.assertNotIn("route-builder", str(out))
        self.assertIn("BSA-01", [x["rule"] for x in out["observations"]])

    def test_interactive_default_and_visible_fallback(self):
        edits = flags()
        data = hunks(*edits)
        self.check(data,"member-fallback",(23,23),2)
        for bad in (hunks(edits[0]), data.replace(b"%||% TRUE", b"%||% FALSE"),
                    data.replace(b"initial <-",b"other <-"), data.replace(b"R6Class",b"custom")):
            self.assertNotIn("member-fallback", str(audit(bad)))
            self.assertTrue(audit(bad)["attention_required"])

    def test_extracted_helper_needs_the_same_return_and_call(self):
        raw = split()
        self.check(raw,"extracted-helper",(30,33),1)
        for bad in (raw.replace(b"+notify(a, b)",b"+notify(b, a)"),
                    raw.replace(b"+x <- a /",b"+x <- b /"),raw.replace(b"+x\n+}",b"+other\n+}")):
            out = audit(bad)
            self.assertIn("scope", [o["rule"] for o in out["observations"]])
            self.assertTrue(out["attention_required"])

    def test_diagnostics_keep_both_coverage_failures(self):
        common = '# label\ncheck(x)\nif (ready) {\n'
        block = common+'  warn(paste(\n    "private-sample-phrase",\n'
        tail = '  run()\n}\n' + 'next_call()\n'*8 + '  }\n}\n'
        extra = '  }\n}\n'
        old = block+common+tail+extra+'done()'
        new = common+tail+'done()'
        for a,b,side in ((old,new,"old_line"),(new,old,"new_line")):
            out = audit(patch(a,b,1), strict_context=True)
            self.assertTrue(out["attention_required"])
            self.assertEqual(out["parsed_hunks"],0)
            self.assertEqual([o["rule"] for o in out["observations"]], ["coverage","coverage"])
            self.assertEqual([o[side] for o in out["observations"]], [4,21])
            self.assertNotIn("private-sample-phrase",str(out))

    def test_unexplained_edits_cannot_be_attributed_to_repetition(self):
        before = 'x <- 1\n  }\n}\n  }\n}\nnext_call()'
        after = 'x <- 2\n  }\n}\nnext_call()'
        row, = audit(patch(before,after,1),strict_context=True)["observations"]
        self.assertEqual(row["rule"],"coverage")
        self.assertNotIn("repeated",row["summary"])

    def test_evaluation_checks_pending_work_and_rendered_flags(self):
        result = audit(hunks(*flags()))
        snap = checked_snapshot(result)
        row = dict(id="id",patch="x",expanded_sha256="y",original=snap,assisted=snap,expanded=snap)
        preserve(row,row)
        with self.assertRaises(ValueError):
            preserve(row, dict(row,original=dict(snap,pending=[])))
        with self.assertRaises(ValueError):
            checked_snapshot(dict(result,attention_required=False))
