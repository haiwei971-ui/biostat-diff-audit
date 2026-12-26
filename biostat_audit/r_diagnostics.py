"""Localize a single exposed parenthesis without repairing either endpoint."""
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


def locate(hunk):
    if hunk.language != "r":
        return None
    try:
        old = boundary(hunk.old, hunk.old_start, hunk.removed)
        new = boundary(hunk.new, hunk.new_start, hunk.added)
    except SyntaxError:
        return None
    if bool(old) == bool(new):
        return None
    side = "prior" if old else "target"
    return f"Unmatched opening parenthesis in the visible {side} R source", new, old
