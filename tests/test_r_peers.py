"""Patch-only relationships require independent visible evidence in a single file."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_r_edges import patch


def series(*edits, gap=8, split=()):
    a = b = 50
    result = b""
    for i, (left, right) in enumerate(edits):
        rows = patch(left, right, a).splitlines(True)
        rows[2] = f"@@ -{a},{len(left.splitlines())} +{b},{len(right.splitlines())} @@\n".encode()
        result += b"".join(rows if not i or i in split else rows[2:])
        a += left.count("\n")+1+gap
        b += right.count("\n")+1+gap
    return result


class PatchEvidence(unittest.TestCase):
    def evidence(self, raw, label, peers):
        report = audit(raw)
        self.assertEqual(report["parsed_hunks"], report["hunks"])
        self.assertEqual(report["observations"], [])
        item, = [x for x in report["boundary_recovery"] if x.get("evidence") == "patch-"+label]
        self.assertEqual(item["supporting_hunks"], peers)
        self.assertIs(item["caller_verified"], False)
        self.assertNotIn("verified_prefix_lines", item)
        self.assertNotIn("after_sha256", report)
        self.assertIn("caller unverified", markdown(report))
        self.assertIn("Inspect the omitted caller", markdown(report))
        self.assertIn(item, sarif(report)["runs"][0]["properties"]["boundary_recovery"])
        self.assertNotIn("private_name", json.dumps([report, markdown(report), sarif(report)]))

    def pending(self, raw):
        report = audit(raw)
        self.assertIn("scope", [o["rule"] for o in report["observations"]])
        self.assertFalse(any("supporting_hunks" in p for p in report["boundary_recovery"]))

    def test_mapping_requires_two_distinct_consumers(self):
        a = ' kind == "a" ~ "red",\n kind == "b" ~ "blue",\n TRUE ~ "other"\n)\nout'
        b = a.replace(" TRUE", ' kind == "private_name" ~ "pink",\n TRUE')
        x = ("k <- FALSE", 'k <- any(obj$key == "private_name")')
        y = ("z <- FALSE", 'z <- all(types == "pink")')
        self.evidence(series((a, b), x, y), "literal-mapping", [2, 3])
        for peer in [x, ("z <- FALSE", 'z <- TRUE # types == "pink"'), ("z <- FALSE", 'z <- "pink"')]:
            self.pending(series((a, b), x, peer))
        self.pending(series((a, b), x, y, split=(2,)))
        self.pending(series((a, b.replace('"private_name"', '"b"')), x, y))
        self.evidence(series(("i <- 1", "i <- 2"), (a, b), x, y, split=(1,)), "literal-mapping", [3, 4])

    def test_forwarding_requires_repeated_visible_calls_and_outer_label(self):
        a = " x,\n a = a,\n b = b,\n c = c\n ),\n level = level,\n mode = mode,"
        b = a.replace("c = c", "c = c,\n mode = mode")
        x = "d <- insight::get_parameters(x)"
        y = "d <- insight::get_parameters(x, mode = mode)"
        self.evidence(series((x, y), (x, y), (a, b)), "forwarding", [1, 2])
        self.pending(series((x, y), (a, b)))
        self.pending(series((x, y), (x, y), (a, b.replace("mode = mode", "other = other", 1))))
        other = (x.replace("insight", "foreign"), y.replace("insight", "foreign"))
        self.pending(series((x, y), (x, y), other, (a, b)))

    def test_vectors_require_one_shared_position(self):
        a = '  "q", "r", "s",\n  "t", "u", "v"\n ),\n type = c(\n  "a", "b", "c",\n  "x", "y", "z",'
        b = a.replace('"t",', '"t", "t",').replace('"a", "b"', '"a",  "b"')
        c = '  "a", "b", "c",\n  "d", "e", "f"\n ),\n stringsAsFactors = FALSE\n)'
        d = c.replace('"d",', '"d", "g",')
        self.evidence(series((a, b), (c, d)), "aligned-vectors", [1])
        self.pending(series((a, b), (c, d), gap=13))
        self.pending(series((a, b), (c, d.replace('"g"', '"d"'))))
        self.pending(series((a, b), (c, c.replace('"e",', '"e", "g",'))))

    def test_control_requires_matching_factory_and_sibling_fields(self):
        a = "    param = x,\n    size = 10,\n    current = data,\n    control = opts\n  )\n  })"
        b = a.replace("= opts", "= control_fit()")
        sibling = (a+"\n})", b.replace("fit()", "fit(trace = TRUE)")+"\n})")
        init = ("opts <- control_fit()", "opts <- control_fit(trace = TRUE)")
        self.evidence(series(sibling, init, (a, b)), "test-control", [1, 2])
        self.pending(series(sibling, (a, b)))
        self.pending(series(sibling, init, init, (a, b)))
        self.pending(series(sibling, init, (a, b.replace("fit", "other"))))
        self.pending(series(tuple(s.replace("size", "other") for s in sibling), init, (a, b)))

    def test_unchanged_join_is_not_a_baseline_for_a_duplicate(self):
        call = "dplyr::left_join(x, y, by = keys)"
        old = "setup()\n"+call+"\nend()"
        new = "setup()\nextra()\n"+call+"\nend()\nmean(v, na.rm = TRUE)\n"+call
        rows = audit(patch(old, new), strict_context=True)["observations"]
        self.assertEqual([(x["rule"], x["old_line"], x["new_line"]) for x in rows],
                         [("BSA-05", None, 54), ("BSA-13", None, 55)])
        self.assertEqual(rows[1]["status"], "needs_context")
        changed, = audit(patch(old, old.replace("keys", "different")), strict_context=True)["observations"]
        self.assertEqual((changed["old_line"], changed["new_line"]), (51, 51))
