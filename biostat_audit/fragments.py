"""Recognize matching, unchanged boundaries around ordinary unified diff edits.

Try these plans only after strict parsing fails. Keep all changed lines intact
and run the same extractors on both sides. No checkout or network access.
"""
import ast
import re
import textwrap
from typing import NamedTuple

from . import r_rules


class Plan(NamedTuple):
    method: str
    prefix: str = ""
    suffix: str = ""
    offset: int = 0


def edges(hunk, old, new):
    changes = [(n - start, len(lines) - (n - start) - 1)
               for lines, start, changed in ((old, hunk.old_start, hunk.removed),
                                             (new, hunk.new_start, hunk.added))
               for n in changed]
    lead = min(a for a, _ in changes)
    tail = min(b for _, b in changes)
    if (min(hunk.old_start, hunk.new_start) <= 1 or min(lead, tail) < 1
            or old[:lead] != new[:lead] or old[-tail:] != new[-tail:]):
        raise SyntaxError("missing shared fragment boundaries")
    return lead, tail


DEF = re.compile(r"(?:async +)?def +[a-zA-Z_]\w* *\(.*\) *:(?: *#.*)?$")


def python_plan(lines, lead, tail):
    if any("\t" in s or s.rstrip().endswith("\\") or '"""' in s or "'''" in s for s in lines):
        raise SyntaxError("ambiguous Python boundary")
    # A closed tail of a literal sequence immediately before an unchanged definition.
    for i, line in enumerate(lines[:lead]):
        if i and DEF.fullmatch(line):
            prefix = "\n".join(lines[:i])
            if not re.fullmatch(r"[\d .,+()\[\]\n-]+", prefix):
                break
            missing, stack = [], []
            for c in prefix:
                if c in "([":
                    stack.append(c)
                elif c in ")]":
                    expected = "(" if c == ")" else "["
                    if stack:
                        if stack.pop() != expected:
                            raise SyntaxError("mismatched sequence")
                    else:
                        missing.append(expected)
            if stack or not 1 <= len(missing) <= 8:
                break
            opening = "".join(reversed(missing))
            tree = ast.parse(opening + prefix, mode="eval")
            if any(not isinstance(n, (ast.Expression, ast.Tuple, ast.List, ast.Constant,
                                      ast.UnaryOp, ast.UAdd, ast.USub, ast.Load)) for n in ast.walk(tree)):
                break
            return Plan("python-literals", opening)

    # The preceding suite is indented, the last context line starts the next function.
    nonempty = [(i, len(s) - len(s.lstrip(" "))) for i, s in enumerate(lines)
                if s.strip() and not s.lstrip().startswith("#")]
    if len(nonempty) < 2:
        raise SyntaxError("missing Python suite")
    last, width = nonempty[-1]
    if (last >= len(lines)-tail and width == 0 and DEF.fullmatch(lines[last])
            and all(w > 0 for _, w in nonempty[:-1])):
        return Plan("python-next-def", "if True:\n", "\n    pass", -1)

    # A fragment can start inside a nested block and dedent to its enclosing body.
    # Both indent levels must occur in unchanged lines. Require a complete first suite.
    base = min(w for _, w in nonempty)
    first, indent = nonempty[0]
    drop = next((i for i, w in nonempty if w < indent), None)
    if (first >= lead or drop is None or drop > lead or indent <= base
            or not any(i >= len(lines)-tail and w == base for i, w in nonempty)):
        raise SyntaxError("no supported indentation transition")
    ast.parse(textwrap.dedent("\n".join(lines[:drop])))
    return Plan("python-indent", "if True:\n", offset=-1)


def r_plan(lines, lead, tail):
    source = "\n".join(lines)
    start = sum(len(s)+1 for s in lines[:lead])
    stop = len(source) - len("\n".join(lines[-tail:]))
    tokens = list(r_rules.lex(source))
    # A stand-alone }) can be the end of the previous test. Balance it with
    # an empty group, never with a delimiter from an edited line.
    prefix = ""
    if lines[0].strip() == "})":
        prefix = "({"
        tokens = tokens[2:]
    if [t.text for t in tokens[:2]] == ["testthat", "::"]:
        tokens = tokens[2:]
    header = [t.text for t in tokens[:5]]
    if (len(header) != 5 or header[:2] != ["test_that", "("] or header[3:] != [",", "{"]
            or tokens[4].end > start or r_rules.text_literal((header[2],)) is None):
        raise SyntaxError("missing unchanged test header")
    stack = []
    for token in tokens:
        w = token.text
        if token.start < start < token.end or token.start < stop < token.end:
            raise SyntaxError("cross-boundary R literal")
        if w in r_rules.CLOSERS:
            stack.append(token)
            if len(stack) > 100:
                raise SyntaxError("nesting limit")
        elif w in r_rules.PAIRS:
            if len(stack) <= 2 or stack.pop().text != r_rules.PAIRS[w]:
                raise SyntaxError("crossed test boundary")
    if len(stack) < 2 or any(t.start < stop for t in stack[2:]):
        raise SyntaxError("unclosed edited expression")
    changed = [t for t in tokens if start <= t.start < stop]
    if changed and changed[-1].text in r_rules.CONTINUE | {"|>", "%>%", "::"}:
        raise SyntaxError("incomplete edited statement")
    return Plan("r-test-block", prefix, "\n" + "".join(r_rules.CLOSERS[t.text] for t in reversed(stack)))


def recover(hunk, extract):
    left, right = hunk.old.split("\n"), hunk.new.split("\n")
    lead, tail = edges(hunk, left, right)
    planner = python_plan if hunk.language == "py" else r_plan
    plan = planner(left, lead, tail)
    if plan != planner(right, lead, tail):
        raise SyntaxError("asymmetric context")
    def parse(source, start):
        if plan.method == "python-indent":
            source = textwrap.dedent(source)
        return extract(plan.prefix + source + plan.suffix, start + plan.offset)
    return parse(hunk.old, hunk.old_start), parse(hunk.new, hunk.new_start), plan.method
