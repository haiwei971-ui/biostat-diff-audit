"""Recognize matching, unchanged boundaries around ordinary unified diff edits.

Try these plans only after strict parsing fails. Keep all changed lines intact
and run the same extractors on both sides. No checkout or network access.
"""
import ast
import re
import textwrap
from bisect import bisect_right
from typing import NamedTuple

from . import r_rules


class Plan(NamedTuple):
    method: str
    prefix: str = ""
    suffix: str = ""
    offset: int = 0
    anchors: tuple = ()


def edges(hunk, old, new):
    changes = [(n - start, len(lines) - (n - start) - 1)
               for lines, start, changed in ((old, hunk.old_start, hunk.removed),
                                             (new, hunk.new_start, hunk.added))
               for n in changed]
    lead = min(a for a, _ in changes)
    tail = min(b for _, b in changes)
    file_start = hunk.language == "r" and hunk.old_start == hunk.new_start == 1
    if (not file_start and (min(hunk.old_start, hunk.new_start) <= 1 or lead < 1)
            or tail < 1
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
    if last.text in ("|>", "%>%"):
        # A pipe migration may leave the next verb on a shared line.
        idx = all_tokens.index(last) + 1
        if idx + 1 < len(all_tokens) and all_tokens[idx+1].text == "::":
            idx += 2
        if (idx + 1 < len(all_tokens) and r_rules.SIMPLE_NAME.fullmatch(all_tokens[idx].text)
                and all_tokens[idx+1].text == "("):
            depth = 0
            for token in all_tokens[idx+1:]:
                depth += (token.text == "(") - (token.text == ")")
                if depth == 0:
                    return
        raise SyntaxError("missing pipeline target")
    if last.text in (r_rules.CONTINUE - {","}) | {"::", ":::", "~", "^", ":"}:
        raise SyntaxError("incomplete edited statement")
    if last.text == ",":
        last_idx = all_tokens.index(last)
        depth = extra_open_parens + sum((t.text == "(") - (t.text == ")") for t in all_tokens[:last_idx])
        if depth <= 0:
            raise SyntaxError("incomplete edited statement")


def _r_margins(tokens, start, stop, on_changed_line, at_top, anchor):
    """Pair cropped context by position, without inventing an enclosing call.

    Missing calls must end before the first edit or begin after the last.
    A brace can span edits when the surrounding block is visible at one edge.
    """
    missing, stack, matched = [], [], {}
    for i, token in enumerate(tokens):
        word = token.text
        if word in r_rules.CLOSERS:
            stack.append(i)
        elif word in r_rules.PAIRS:
            if not stack:
                missing.append(i)
            else:
                opening = stack.pop()
                if tokens[opening].text != r_rules.PAIRS[word]:
                    raise SyntaxError("crossed R delimiters")
                matched[i] = opening
        if len(stack) > 100 or len(missing) > 100:
            raise SyntaxError("nesting limit")
    if not (missing or stack) or (at_top and missing):
        raise SyntaxError("no supported R boundary")

    anchors = tuple(anchor(tokens[i]) for i in missing + stack)
    for i in missing:
        if tokens[i].text != "}" and tokens[i].start >= start:
            raise SyntaxError("unknown outer call or subscript")
    for i in stack:
        if tokens[i].start >= stop:
            continue
        # Only a recognizable block may enclose edits. In particular, never
        # complete an unfinished call, subscript or anonymous wrapper.
        prev = tokens[i-1].text if i else ""
        opening = matched.get(i-1, 0)
        keyword = tokens[opening-1].text if opening else ""
        if tokens[i].text != "{" or not (
                prev in ("else", "repeat") or keyword in ("function", "if", "for", "while")):
            raise SyntaxError("unknown surrounding block")

    _check_changed_complete(tokens, on_changed_line, sum(tokens[i].text == ")" for i in missing))
    last = tokens[-1].text
    if last in (r_rules.CONTINUE - {","}) | {"|>", "%>%", "::", ":::", "~", "^", ":"}:
        raise SyntaxError("unfinished trailing expression")
    if last == "," and not (stack and tokens[stack[-1]].text == "("):
        raise SyntaxError("unfinished trailing argument")
    prefix = "".join(r_rules.PAIRS[tokens[i].text] for i in reversed(missing))
    suffix = "".join(r_rules.CLOSERS[tokens[i].text] for i in reversed(stack))
    return Plan("r-context-edges", prefix, "\n" + suffix if suffix else "", anchors=anchors)


def r_plan(lines, lead, tail, changed_zero_based, at_top=False):
    source = "\n".join(lines)
    start = sum(len(s)+1 for s in lines[:lead])
    stop = len(source) - len("\n".join(lines[-tail:]))
    breaks = [idx for idx, ch in enumerate(source) if ch == "\n"]

    # Number unchanged lines in common order, even between separate runs
    # of edits. Equal delimiter strings alone can mask a shifted boundary.
    common_lines = (i for i in range(len(lines)) if i not in changed_zero_based)
    shared = {ln: n for n, ln in enumerate(common_lines)}

    def anchor(tok):
        line = bisect_right(breaks, tok.start)
        if line not in shared:
            raise SyntaxError("unmatched delimiter on edited line")
        column = tok.start - (breaks[line - 1] + 1 if line else 0)
        return shared[line], column, tok.text

    def on_changed_line(tok):
        first_ln = bisect_right(breaks, tok.start)
        # Multiline literals are checked below before either plan runs.
        return first_ln in changed_zero_based

    all_tokens = list(r_rules.lex(source))
    for token in all_tokens:
        if token.start < start < token.end or token.start < stop < token.end:
            raise SyntaxError("cross-boundary R literal")
        first_ln = bisect_right(breaks, token.start)
        last_ln = bisect_right(breaks, token.end - 1)
        if first_ln != last_ln and len({ln in changed_zero_based for ln in range(first_ln, last_ln + 1)}) > 1:
            raise SyntaxError("cross-boundary R literal")

    if not lead and any(t.start < stop for t in all_tokens):
        raise SyntaxError("missing leading context")
    if at_top and any("\n" in source[t.start:t.end] for t in all_tokens):
        raise SyntaxError("ambiguous first hunk with multiline literal")
    try:
        plan = _r_scope(lines, lead, tail, stop, all_tokens, on_changed_line)
    except SyntaxError:
        return _r_margins(all_tokens, start, stop, on_changed_line, at_top, anchor)
    if at_top and plan.prefix:
        raise SyntaxError("opening delimiter before start of file")
    return plan


def _r_scope(lines, lead, tail, stop, all_tokens, on_changed_line):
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
        plan = r_plan(left, lead, tail, old_changed, hunk.old_start == 1)
        if plan != r_plan(right, lead, tail, new_changed, hunk.new_start == 1):
            raise SyntaxError("asymmetric context")
    def parse(source, start):
        if plan.method == "python-indent":
            source = textwrap.dedent(source)
        return extract(plan.prefix + source + plan.suffix, start + plan.offset)
    return parse(hunk.old, hunk.old_start), parse(hunk.new, hunk.new_start), plan.method
