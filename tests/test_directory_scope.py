"""Directory test boundaries must not hide an inserted unconditional skip."""
import unittest

from biostat_audit import audit, r_rules
from tests.test_r_edges import patch


def directory(title, body):
    return f'test_with_dir("{title}", {{\n{body}\n}})'


class DirectoryScope(unittest.TestCase):
    def test_only_the_target_suite_can_supply_a_previous_skip(self):
        neighbors = [directory(name, '  if (offline) { skip("network") }') for name in ("left", "right")]
        # An existing unconditional call in the target survives the edit.
        body = '  skip_on_ci()\n  work()\n  check()\n  skip("late")'
        target = directory('target', body)
        old = '\n\n'.join(neighbors + [target])
        insertion = '  skip("temporarily disabled")\n'
        new = old.replace('  skip_on_ci()', insertion+'  skip_on_ci()')
        full = audit(patch(old,new,1),strict_context=True)
        partial = '})\n\ntest_with_dir("target", {\n  skip_on_ci()\n  work()\n  check()'
        start = old[:old.index('test_with_dir("target"')].count("\n")-1
        short = audit(patch(partial,partial.replace('  skip_on_ci()',insertion+'  skip_on_ci()'),start))
        self.assertEqual(full["observations"],short["observations"])
        row, = full["observations"]
        self.assertEqual((row["rule"], row["status"], row["priority"], row["old_line"], row["new_line"]),
                         ("BSA-01","review","high",None,new.splitlines().index(insertion.strip("\n"))+1))
        self.assertNotIn("target",str(row))
        self.assertNotIn("temporarily disabled",str(row))

    def test_removed_neighbor_cannot_cancel_a_skip_in_another_suite(self):
        a = directory("left", "  skip()") + "\n" + directory("right", "  work()")
        b = directory("left", "  work()") + "\n" + directory("right", "  skip()")
        row, = audit(patch(a,b,1), strict_context=True)["observations"]
        self.assertEqual((row["rule"], row["status"], row["old_line"], row["new_line"]),
                         ("BSA-01", "review", None, 5))

    def test_title_edit_alone_and_same_line_body_do_not_introduce_a_skip(self):
        old = directory("left", "  skip()")
        for source in (old, old.replace("test_with_dir", "test_that")):
            self.assertEqual(audit(patch(source, source.replace("left","right"),1))["observations"], [])

    def test_surviving_conditional_sites_cannot_consume_a_new_skip(self):
        old = directory("one",'  if (a) { skip("a") }\n  if (b) { skip("b") }\n  run()')
        new = old.replace("run()", 'skip("not today")\n  run()')
        row, = audit(patch(old,new,1), strict_context=True)["observations"]
        self.assertEqual((row["status"], row["old_line"]), ("review", None))

    def test_two_edited_candidates_still_need_context(self):
        old = directory("one", '  if (a) { skip("a") }\n  if (b) { skip("b") }')
        new = directory("one", '  skip("changed")')
        row, = audit(patch(old,new,1), strict_context=True)["observations"]
        self.assertEqual((row["status"], row["old_line"]), ("needs_context", None))

    def test_else_arm_is_conditional_and_the_next_statement_is_not(self):
        old = 'if (offline) log() else { work() }'
        for new in ('if (offline) log() else { skip() }', 'if (offline) log() else testthat::skip()'):
            row, = audit(patch(old, new, 1))["observations"]
            self.assertEqual(row["status"], "needs_context")
        old = "if (offline) flag"
        row, = audit(patch(old, old+"\nskip()", 1))["observations"]
        self.assertEqual(row["status"], "review")

    def test_guard_removal_changes_a_surviving_skip(self):
        old = 'skip()\nif (offline) {\n  skip()\n}'
        new = 'skip()\n  skip()'
        for strict in (True, False):
            row, = audit(patch(old,new,1), strict_context=strict)["observations"]
            self.assertEqual((row["rule"], row["status"], row["old_line"], row["new_line"]),
                             ("BSA-01", "review", 3, 2))
            self.assertEqual(audit(patch(new,old,1),strict_context=strict)["observations"], [])

    def test_unedited_multiline_site_survives_an_offset(self):
        old = 'if (offline) {\n  skip(\n    "slow"\n  )\n}\nwork()'
        new = 'setup()\n' + old + '\nskip()'
        row, = audit(patch(old,new,1))["observations"]
        self.assertEqual((row["status"],row["old_line"],row["new_line"]), ("review", None, 8))

    def test_whitespace_escapes_do_not_create_code_or_move_lines(self):
        for escape in (r"\n", r"\t", r"\r"):
            old = "`skip()" + escape + "x` <- 1\nwork()"
            row, = audit(patch(old,old+"\nskip()",1),strict_context=True)["observations"]
            self.assertEqual((row["rule"], row["new_line"]), ("BSA-01", 3))
        with self.assertRaises(SyntaxError):
            list(r_rules.lex(r"`x\z`"))

    def test_only_literal_braced_directory_calls_are_scoped(self):
        def key(text):
            fact, = r_rules.extract(text, 1, (), ())
            return fact.key
        named = key(directory("suite", "  skip()"))
        self.assertNotEqual(named, key(directory("suite", "  skip()").replace("test_with_dir","test_that")))
        self.assertNotEqual(named, key(directory("other", "  skip()")))
        for line in ('foreign::test_with_dir("suite", {skip()})',
                     'obj$test_with_dir("suite", {skip()})',
                     'test_with_dir(title, {skip()})',
                     'test_with_dir("suite", skip())',
                     'test_with_dir("suite", {skip()}, hook())'):
            self.assertEqual(key(line),key('skip()'))

    def test_scope_does_not_leak_to_next_statement(self):
        old = directory("first", "  skip()")+'\n\nset.seed(3)'
        new = old+'\nskip()'
        row, = audit(patch(old,new,1),strict_context=True)["observations"]
        self.assertEqual((row["rule"],row["status"],row["new_line"]),("BSA-01","review",6))
