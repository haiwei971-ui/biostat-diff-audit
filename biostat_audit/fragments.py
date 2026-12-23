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


def _test_header_at(tokens, idx):
    cur = idx
    if [t.text for t in tokens[cur:cur+2]] == ["testthat", "::"]:
        cur += 2
    header = [t.text for t in tokens[cur:cur+5]]
    if (len(header) != 5 or header[:2] != ["test_that", "("] or header[3:] != [",", "{"]
            or r_rules.text_literal((header[2],)) is None):
        return None
    return cur + 4  # index of '{'


def _next_function_at(tokens, idx):
    if (idx + 3 < len(tokens)
            and r_rules.field_name((tokens[idx].text,))
            and tokens[idx + 1].text in ("<-", "=")
            and tokens[idx + 2].text == "function"
            and tokens[idx + 3].text == "("):
        return idx + 3  # index of '('
    return None


def _check_changed_complete(all_tokens, on_changed_line, extra_open_parens=0):
    changed = [t for t in all_tokens if on_changed_line(t)]
    if not changed:
        return
    last = changed[-1]
    if last.text in (r_rules.CONTINUE - {","}) | {"|>", "%>%", "::"}:
        raise SyntaxError("incomplete edited statement")
    if last.text == ",":
        last_idx = all_tokens.index(last)
        depth = extra_open_parens + sum((t.text == "(") - (t.text == ")") for t in all_tokens[:last_idx])
        if depth <= 0:
            raise SyntaxError("incomplete edited statement")


def r_plan(lines, lead, tail, changed_zero_based):
    source = "\n".join(lines)
    start = sum(len(s)+1 for s in lines[:lead])
    stop = len(source) - len("\n".join(lines[-tail:]))
    breaks = [idx for idx, ch in enumerate(source) if ch == "\n"]
    from bisect import bisect_right

    def on_changed_line(tok):
        first_ln = bisect_right(breaks, tok.start)
        last_ln = bisect_right(breaks, max(tok.start, token_end(tok)))
        return any(ln in changed_zero_based for ln in range(first_ln, last_ln + 1))

    def token_end(tok):
        return max(tok.start, tok.end - 1)

    all_tokens = list(r_rules.lex(source))
    for token in all_tokens:
        if token.start < start < token.end or token.start < stop < token.end:
            raise SyntaxError("cross-boundary R literal")
        first_ln = bisect_right(breaks, token.start)
        last_ln = bisect_right(breaks, token_end(token))
        if first_ln != last_ln and len({ln in changed_zero_based for ln in range(first_ln, last_ln + 1)}) > 1:
            raise SyntaxError("cross-boundary R literal")

    # 1. Check for a balanced top-level edit followed by an unchanged trailing `name <- function(...` header.
    if all_tokens:
        fn_stack = []
        fn_ok = True
        trailing_fn = False
        i = 0
        while i < len(all_tokens):
            if not fn_stack and all_tokens[i].start >= stop:
                open_idx = _next_function_at(all_tokens, i)
                if open_idx is not None:
                    trailing_fn = True
                    fn_stack.append(all_tokens[open_idx])
                    i = open_idx + 1
                    continue
            tok = all_tokens[i]
            if tok.text in r_rules.CLOSERS:
                fn_stack.append(tok)
                if len(fn_stack) > 100:
                    fn_ok = False
                    break
            elif tok.text in r_rules.PAIRS:
                if not fn_stack or fn_stack.pop().text != r_rules.PAIRS[tok.text]:
                    fn_ok = False
                    break
            i += 1
        if fn_ok and trailing_fn and fn_stack and all(not on_changed_line(t) for t in fn_stack):
            _check_changed_complete(all_tokens, on_changed_line)
            last_w = all_tokens[-1].text
            pad = ""
            if last_w == "," and fn_stack[-1].text == "(":
                pad = " .__arg__"
            elif last_w in ("|>", "%>%"):
                pad = " .__tail__()"
            elif last_w in (r_rules.CONTINUE - {","}) | {"::"}:
                pad = " NULL"
            closers = "".join(r_rules.CLOSERS[t.text] for t in reversed(fn_stack))
            body = " {}" if "}" not in closers else ""
            return Plan("r-next-function", "", pad + closers + body)

    # 2. An unchanged column-zero `})` (either closing a preceding test in `lead`
    # or closing the edited test in `tail`) can be balanced with inert opening
    # delimiters only when every unmatched closer lies on an unchanged line.
    prefix = ""
    saw_test = False
    tokens = all_tokens
    unchanged_close_lines = [
        k for k in (*range(lead), *range(len(lines) - tail, len(lines)))
        if (lines[k].strip() == "})" if k < lead else lines[k].rstrip() == "})")
    ]
    close_line = unchanged_close_lines[0] if unchanged_close_lines else None
    if close_line is not None:
        cutoff = sum(len(s)+1 for s in lines[:close_line+1])
        lead_count = sum(1 for t in tokens if t.end <= cutoff)
        pre_stack = []
        unmatched_closers = []
        for t in tokens[:lead_count]:
            if t.text in r_rules.CLOSERS:
                pre_stack.append(t)
            elif t.text in r_rules.PAIRS:
                if pre_stack:
                    if pre_stack.pop().text != r_rules.PAIRS[t.text]:
                        raise SyntaxError("crossed test boundary")
                else:
                    if on_changed_line(t):
                        raise SyntaxError("unclosed edited expression")
                    unmatched_closers.append(t.text)
        if pre_stack or len(unmatched_closers) < 2 or unmatched_closers[-2:] != ["}", ")"]:
            raise SyntaxError("missing unchanged test header")
        prefix = "".join(r_rules.PAIRS[c] for c in reversed(unmatched_closers))
        saw_test = close_line >= len(lines) - tail
        tokens = tokens[lead_count:]

    _check_changed_complete(all_tokens, on_changed_line, prefix.count("("))

    if not tokens and not saw_test:
        raise SyntaxError("missing unchanged test header")

    stack = []
    current_test_unchanged = False
    i = 0
    while i < len(tokens):
        if not stack:
            brace_idx = _test_header_at(tokens, i)
            if brace_idx is None:
                raise SyntaxError("missing unchanged test header")
            saw_test = True
            current_test_unchanged = not any(on_changed_line(t) for t in tokens[i:brace_idx+1])
            stack.append(tokens[brace_idx - 3])  # '('
            stack.append(tokens[brace_idx])      # '{'
            i = brace_idx + 1
            continue
        token = tokens[i]
        w = token.text
        if w in r_rules.CLOSERS:
            stack.append(token)
            if len(stack) > 100:
                raise SyntaxError("nesting limit")
        elif w in r_rules.PAIRS:
            if not stack or stack.pop().text != r_rules.PAIRS[w]:
                raise SyntaxError("crossed test boundary")
            if len(stack) == 1:
                if i + 1 >= len(tokens) or tokens[i + 1].text != ")":
                    raise SyntaxError("crossed test boundary")
                stack.pop()
                i += 2
                continue
        i += 1

    if not saw_test:
        raise SyntaxError("missing unchanged test header")
    if stack:
        if len(stack) < 2 or not current_test_unchanged:
            raise SyntaxError("missing unchanged test header")
        if any(on_changed_line(t) for t in stack[2:]):
            raise SyntaxError("unclosed edited expression")
    tail_pad = ""
    if tokens and not on_changed_line(tokens[-1]):
        last_w = tokens[-1].text
        if last_w in ("|>", "%>%"):
            tail_pad = " .__tail__()"
        elif last_w in (r_rules.CONTINUE - {","}) | {"::"}:
            tail_pad = " NULL"
        elif last_w == "," and not (stack and stack[-1].text == "("):
            raise SyntaxError("incomplete trailing expression")
    suffix = tail_pad + ("\n" + "".join(r_rules.CLOSERS[t.text] for t in reversed(stack)) if stack else "")
    if not prefix and not suffix:
        raise SyntaxError("no boundary recovery needed")
    return Plan("r-test-block", prefix, suffix)


def recover(hunk, extract):
    left, right = hunk.old.split("\n"), hunk.new.split("\n")
    lead, tail = edges(hunk, left, right)
    if hunk.language == "py":
        plan = python_plan(left, lead, tail)
        if plan != python_plan(right, lead, tail):
            raise SyntaxError("asymmetric context")
    else:
        old_changed = {n - hunk.old_start for n in hunk.removed}
        new_changed = {n - hunk.new_start for n in hunk.added}
        plan = r_plan(left, lead, tail, old_changed)
        if plan != r_plan(right, lead, tail, new_changed):
            raise SyntaxError("asymmetric context")
    def parse(source, start):
        if plan.method == "python-indent":
            source = textwrap.dedent(source)
        return extract(plan.prefix + source + plan.suffix, start + plan.offset)
    return parse(hunk.old, hunk.old_start), parse(hunk.new, hunk.new_start), plan.method
