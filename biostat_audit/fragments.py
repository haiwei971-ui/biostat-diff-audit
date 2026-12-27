"""Recognize matching, unchanged boundaries around ordinary unified diff edits.

Try these plans only after strict parsing fails. Keep all changed lines intact
and run the same extractors on both sides. No checkout or network access.
"""
import ast
import re
import textwrap
from bisect import bisect_right
from typing import NamedTuple

from . import (r_blocks, r_boundaries, r_cuts, r_edges, r_extensions, r_frames, r_guards, r_paired, r_rules,
               r_sequences, r_test_edges, r_test_runs, r_tolerance, r_widget_edges)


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


def _check_changed_complete(all_tokens, on_changed_line, extra_open_parens=0, *, paired=False):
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
            if paired:
                # The paired test-sequence recognizer must prove this pipe
                # migration using both sides before accepting a cropped verb.
                return all_tokens.index(last)
        raise SyntaxError("missing pipeline target")
    if last.text in (r_rules.CONTINUE - {","}) | {"::", ":::", "~", "^", ":"}:
        raise SyntaxError("incomplete edited statement")
    if last.text == ",":
        last_idx = all_tokens.index(last)
        depth = extra_open_parens + sum((t.text == "(") - (t.text == ")") for t in all_tokens[:last_idx])
        if depth <= 0:
            raise SyntaxError("incomplete edited statement")


def _margins(source, tokens, start, stop, on_changed_line, at_top, anchor, extended=False, plot=False):
    """Check lexical limits once before comparing the two sides."""
    missing, stack, matched = r_edges.delimiters(tokens)
    middle = extended and not missing and not stack and not at_top
    if not tokens or not (missing or stack or middle) or (at_top and missing):
        raise SyntaxError("no supported R boundary")

    extra = sum(tokens[i].text == ")" for i in missing)
    outer_comma = extended and not at_top and not stack and tokens[-1].text == ","
    if outer_comma:
        extra += 1  # Only a validated interior list can use this grouping.
    pipe = _check_changed_complete(tokens, on_changed_line, extra, paired=True)
    last = tokens[-1].text
    if plot and last == "+":
        r_edges.require(missing and not stack and len(tokens) >= 2 and tokens[-2].text == ")")
        anchor(tokens[-1])
    elif middle and last == "<-":
        anchor(tokens[-1])
    elif extended and last in r_rules.PIPES:
        anchor(tokens[-1])
    elif last in (r_rules.CONTINUE - {","}) | {"|>", "%>%", "::", ":::", "~", "^", ":"}:
        raise SyntaxError("unfinished trailing expression")
    if last == "," and not outer_comma and not (stack and tokens[stack[-1]].text == "("):
        raise SyntaxError("unfinished trailing argument")
    return r_edges.Side(source, tokens, start, stop, on_changed_line, anchor, missing, stack, matched, pipe)


def r_plan(lines, lead, tail, changed_zero_based, at_top=False, extended=False, *, plot=False):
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

    if not lead and not (extended and at_top) and any(t.start < stop for t in all_tokens):
        raise SyntaxError("missing leading context")
    if at_top and any("\n" in source[t.start:t.end] for t in all_tokens):
        raise SyntaxError("ambiguous first hunk with multiline literal")
    if extended:
        return _margins(source, all_tokens, start, stop, on_changed_line, at_top, anchor, True, plot)
    try:
        plan = _r_scope(lines, lead, tail, stop, all_tokens, on_changed_line)
    except SyntaxError:
        return _margins(source, all_tokens, start, stop, on_changed_line, at_top, anchor)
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


def _recognize(a, b, extended, lead, at_top):
    if not extended:
        return r_edges.recognize(a, b)
    if not lead:
        if a.right == "(":
            return r_sequences.preamble(a, b)
        try:
            return r_boundaries.test_boundary(a, b, True)
        except SyntaxError:
            try:
                return r_test_edges.recognize(a, b, True)
            except SyntaxError:
                return r_test_runs.recover(a, b, at_top)
    if any(x.missing and not x.stack and x.words[-1] == "," for x in (a, b)):
        if a.left == b.left == ")" and a.words != b.words:
            r_edges.require(r_blocks.forwarded(a) == r_blocks.forwarded(b))
            return "r-forwarded-fields", r_extensions.HIDDEN
        return r_sequences.recognize(a, b)
    for check in (r_extensions.recognize, r_boundaries.recognize, r_sequences.recognize,
                  r_test_edges.recognize, r_blocks.recognize):
        try:
            if check in (r_boundaries.recognize, r_test_edges.recognize):
                return check(a, b, at_top=at_top)
            return check(a, b)
        except SyntaxError:
            continue
    return r_test_runs.recover(a, b, at_top)


def _plan(hunk, extended=False):
    left, right = hunk.old.split("\n"), hunk.new.split("\n")
    if (extended and min(hunk.old_start, hunk.new_start) > 1
            and bool(hunk.removed) != bool(hunk.added)):
        short, long = (left, right) if hunk.added else (right, left)
        if long[:len(short)] == short:
            edits = hunk.added or hunk.removed
            start = hunk.new_start if hunk.added else hunk.old_start
            if min(edits) >= start + len(short):
                prefix = r_extensions.terminal(short, long)
                return Plan("r-terminal-block", prefix), None
    try:
        lead, tail = edges(hunk, left, right)
    except SyntaxError:
        if not extended:
            raise
        return Plan("r-terminal-sequence", r_extensions.split_tail(hunk, left, right)), None
    if (extended and min(hunk.old_start, hunk.new_start) > 1 and lead == 3 and tail >= 2
            and re.fullmatch(r' +[A-Za-z]+(?: +[A-Za-z]+)+[.!?]"', left[0])
            and [line.strip() for line in left[1:3]] == [")", "}"]):
        # A prose string ends on the first shared line. No changed text can
        # be part of the literal. Require a complete conditional beyond it.
        for lines in (left, right):
            body, pairs = r_rules.tokenize("\n".join(lines[lead:]))
            words = [t.text for t in body]
            start = len(lines)-tail-lead
            r_edges.require(start in (0, 1) and (not start or r_rules.field_name(words[:1]))
                            and words[start:start+2] == ["if", "("] and start+1 in pairs)
            brace = pairs[start+1]+1
            r_edges.require(words[brace:brace+1] == ["{"] and pairs.get(brace) == len(words)-1)
            r_sequences.check_ends(words)
        return Plan("r-string-end", '{("'), None
    scope = None
    if hunk.language == "py":
        plan = python_plan(left, lead, tail)
        if plan != python_plan(right, lead, tail):
            raise SyntaxError("asymmetric context")
    else:
        old_changed = {n - hunk.old_start for n in hunk.removed}
        new_changed = {n - hunk.new_start for n in hunk.added}
        a = r_plan(left, lead, tail, old_changed, hunk.old_start == 1, extended)
        b = r_plan(right, lead, tail, new_changed, hunk.new_start == 1, extended)
        if isinstance(a, Plan) or isinstance(b, Plan):
            if a != b:
                raise SyntaxError("asymmetric context")
            plan = a
        else:
            # A split assertion is the only plan with different neutral margins per side.
            try:
                method, scope = _recognize(a, b, extended, lead, hunk.old_start == hunk.new_start == 1)
            except SyntaxError:
                if not extended or not lead:
                    raise
                method = r_paired.recognize(a, b)
            prefix = "".join(r_rules.PAIRS[t] for t in reversed(a.left))
            suffix = "".join(r_rules.CLOSERS[t] for t in reversed(a.right))
            if method == "r-literal-fields" and not a.left:
                prefix, suffix = "(", ")"
            grouped = ("r-method-list", "r-literal-rows", "r-commented-call", "r-forwarded-fields")
            if (method in grouped or method.startswith("r-paired-") and not a.stack) and a.words[-1] == ",":
                prefix, suffix = "(" + prefix, suffix + ")"
            pad = " .__tail__()" if a.words[-1] in r_rules.PIPES else ""
            if method == "r-assignment-tail":
                pad = " .__unseen_rhs__"
            plan = Plan(method, prefix, pad + ("\n" + suffix if suffix else ""))

    if scope:
        if plan.method == "r-function-split":
            scope = (scope, b.boundary_line(hunk.new_start), a.boundary_line(hunk.old_start))
        else:
            scope = (scope, min(hunk.added, default=None), min(hunk.removed, default=None))

    return plan, scope


def plot_layers(a, b):
    """A shared trailing plus with complete layer calls or named fields."""
    r_edges.require(a.left == b.left and a.left in (")", "))")
                    and a.anchors(a.missing) == b.anchors(b.missing))
    hidden = False
    for s in (a, b):
        w = s.words
        r_sequences.check_ends(w)
        r_edges.require(w[-2:] == [")", "+"] and s.trailing([-2, -1]))
        if s.tokens[s.missing[-1]].start >= s.stop:
            first = 0
            for end in s.missing:
                if first:
                    r_edges.require(w[first] == ",")
                    first += 1
                s.fields(first, end)
                args, named = r_rules.arguments(w, first, end, s.pairs)
                r_edges.require(not args and len(named) >= 2)
                first = end+1
            r_edges.require(first == len(w)-1)
            hidden = True
        else:
            s.leading(s.missing)
            r_edges.require("ggplot2" in w and all(
                t.text not in r_rules.CALLS for t in s.tokens if s.changed(t)))
    return Plan("r-clipped-fields" if hidden else "r-plot-layers", "("*len(a.left), " NULL")


def paired_fallback(hunk):
    left, right = hunk.old.split("\n"), hunk.new.split("\n")
    try:
        lead, tail = edges(hunk, left, right)
    except SyntaxError:
        if min(hunk.old_start, hunk.new_start) <= 1 or left[:2] != right[:2]:
            raise
        lead, tail = 2, 0
    if tail:
        try:
            return Plan(*r_widget_edges.recover(hunk, lead, tail))
        except SyntaxError:
            pass
    plot = tail >= 2 and left[-1].strip().endswith(") +")
    a, b = (r_plan(lines, lead, tail, {n-start for n in edits}, start == 1, True, plot=plot)
            for lines, start, edits in ((left, hunk.old_start, hunk.removed),
                                         (right, hunk.new_start, hunk.added)))
    # An invalid standalone guard must never pass through the more general
    # call or declaration recognizers after the test-specific plan fails.
    r_edges.require(max(len(a.tokens), len(b.tokens)) <= 4096)
    calls = [r_guards.guards(side) for side in (a, b)]
    if plot:
        return plot_layers(a, b)
    if not tail and (a.stack or b.stack):
        raise SyntaxError("unclosed terminal fragment")
    try:
        method = r_guards.recover(a, b, hunk.old_start == hunk.new_start == 1, calls)
    except SyntaxError:
        if not tail:
            method = r_frames.terminal(a, b)
        else:
            if tail < 2 or lead < 2 and a.words != b.words and hunk.old_start != 1:
                raise
            method = r_frames.recognize(a, b, hunk.old_start == hunk.new_start == 1)
    prefix = "".join(r_rules.PAIRS[t] for t in reversed(a.left))
    suffix = "".join(r_rules.CLOSERS[t] for t in reversed(a.right))
    if a.words[-1] == "," and not a.right:
        r_edges.require(b.words[-1] == ",")
        prefix, suffix = "("+prefix, suffix+")"
    pad = " .__tail__()" if a.words[-1] in r_rules.PIPES else ""
    return Plan(method, prefix, pad + "\n" + suffix)


def recover(hunk, extract):
    try:
        plan, scope = _plan(hunk)
    except SyntaxError:
        if hunk.language != "r":
            raise
        try:
            plan, scope = _plan(hunk, extended=True)
        except SyntaxError:
            try:
                plan, scope = paired_fallback(hunk), None
            except SyntaxError:
                left, right = hunk.old.split("\n"), hunk.new.split("\n")
                try:
                    lead, tail = edges(hunk, left, right)
                except SyntaxError:
                    short, long = sorted((left, right), key=len)
                    r_edges.require(min(hunk.old_start, hunk.new_start) > 1 and
                                    len(short) >= 3 and long[:len(short)] == short)
                    lead, tail = len(short), 0
                return r_cuts.recover(hunk, lead, tail, extract)
            if plan.method in ("r-member-fields", "r-clipped-fields"):
                scope = (r_extensions.HIDDEN, min(hunk.added, default=None), min(hunk.removed, default=None))

    def parse(source, start):
        if plan.method == "python-indent":
            source = textwrap.dedent(source)
        prefix, suffix = plan.prefix, plan.suffix
        if plan.method == "r-test-split":
            tokens = list(r_rules.lex(source))
            left, right, _ = r_edges.delimiters(tokens)
            prefix = "".join(r_rules.PAIRS[tokens[k].text] for k in reversed(left))
            suffix = "\n"+"".join(r_rules.CLOSERS[tokens[k].text] for k in reversed(right))
        return extract(prefix + source + suffix, start + plan.offset)
    old = parse(hunk.old, hunk.old_start)
    new = parse(hunk.new, hunk.new_start)
    if plan.method == "r-test-block" and plan.prefix == "({(":
        scope = r_tolerance.compare(hunk, old, new)
    return old, new, plan.method, scope
