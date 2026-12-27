"""Localize a single exposed parenthesis without repairing either endpoint."""
from bisect import bisect_left

from . import r_rules as r


def boundary(source, first, edits):
    stack = []
    for t in r.lex(source):
        if t.text in r.CLOSERS:
            if len(stack) >= 100:
                raise SyntaxError
            stack.append(t)
        elif t.text in r.PAIRS:
            if not stack:
                raise SyntaxError
            if stack[-1].text != r.PAIRS[t.text]:
                # A crossed brace is evidence even if the rest of the file
                # contains balanced groups. Stop at the first contradiction.
                if t.text != "}" or stack[-1].text != "(":
                    raise SyntaxError
                break
            stack.pop()
    def position(t):
        return first + source.count("\n", 0, t.start)
    # Surrounding, unedited control blocks can be clipped in a patch.
    issue = None
    if stack and stack[-1].text == "(" and position(stack[-1]) in edits:
        issue = position(stack.pop())
    if any(t.text != "{" or position(t) in edits for t in stack):
        raise SyntaxError
    return issue


def function_edges(source, first, edits):
    """Index visible function signatures by an unedited opening line.

    Only diagnose a brace immediately after a bare formal or simple default.
    Braced defaults and nested expressions are valid R. Internal punctuation
    in comments or strings is never structural.
    """
    stack, edges, recent = [], {}, []
    edits = set(edits)
    ordered = sorted(edits)
    line, pos = first, 0
    for token in r.lex(source):
        line += source.count("\n", pos, token.start)
        pos = token.start
        word = token.text
        if stack and stack[-1][1] is not None and word in ("{", ")"):
            ordinal = stack[-1][1]
            kind = None
            if word == ")" and line in edits:
                kind = "closed"
            elif (word == "{" and line in edits and len(recent) >= 2
                  and recent[-2] in ("(", ",", "=") and r.SIMPLE_NAME.fullmatch(recent[-1])):
                kind = "interrupted"
            if kind:
                edges[ordinal] = (kind, line) if ordinal not in edges else None
        if word in r.CLOSERS:
            if len(stack) >= 100:
                raise SyntaxError
            opening = None
            if word == "(" and recent[-1:] == ["function"] and line not in edits:
                opening = line - first - bisect_left(ordered, line)
            stack.append((word, opening))
        elif word in r.PAIRS:
            if not stack or stack[-1][0] != r.PAIRS[word]:
                break
            stack.pop()
        recent = recent[-1:] + [word]
    return edges


def signature(hunk):
    prior = function_edges(hunk.old, hunk.old_start, hunk.removed)
    target = function_edges(hunk.new, hunk.new_start, hunk.added)
    candidates = []
    for k in prior.keys() & target.keys():
        a, b = prior[k], target[k]
        if a and b and a[0] != b[0]:
            if a[0] == "interrupted":
                candidates.append(("prior", None, a[1]))
            else:
                candidates.append(("target", b[1], None))
    if len(candidates) == 1:
        side, new, old = candidates[0]
        return f"Check for a missing closing parenthesis before the {side} R function body", new, old


def locate(hunk):
    if hunk.language != "r":
        return None
    try:
        issue = signature(hunk)
        if issue:
            return issue
        old = boundary(hunk.old, hunk.old_start, hunk.removed)
        new = boundary(hunk.new, hunk.new_start, hunk.added)
    except SyntaxError:
        return None
    if bool(old) == bool(new):
        return None
    side = "prior" if old else "target"
    return f"Unmatched opening parenthesis in the visible {side} R source", new, old
