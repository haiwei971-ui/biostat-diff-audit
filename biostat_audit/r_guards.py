"""Recover visible testthat guards without inventing an omitted caller."""
from . import r_rules as r
from .r_boundaries import guard_lines
from .r_edges import require
from .r_sequences import check_ends
from .r_test_runs import test_header


def guards(s):
    """Only complete, standalone calls can anchor a cropped test."""
    found = []
    for i, name in enumerate(s.words):
        if name not in r.ENVIRONMENT or not s.changed(s.tokens[i]):
            continue
        op = i+1
        require(op in s.pairs and s.words[op] == "(")
        end = s.pairs[op]
        start = i-2 if i >= 2 and s.words[i-1] == "::" else i
        guard_lines(s, start, end+1)
        require(all(s.changed(t) for t in s.tokens[start:end+1]))
        if name == "skip_if_not_installed":
            args, _ = r.arguments(s.words, op+1, end, s.pairs)
            require(args and r.text_literal(args[0]))
        found.append(start)
    return found


def appended(s):
    """A shared test end followed only by complete new tests."""
    w = s.words
    require(s.left == "})" and not s.right)
    brace, close = s.missing
    require(brace+1 == close and s.line(brace) == "})" and
            any(name.startswith("expect_") and k+1 in s.pairs for k, name in enumerate(w[:brace])))
    k = close+1
    while k < len(w):
        op = k + (3 if w[k:k+2] == ["testthat", "::"] else 1)
        require(op in s.pairs and test_header(s, op) == k)
        end = s.pairs[op]
        require(s.pairs.get(op+3) == end-1 and s.line(end) == "})"
                and all(s.changed(t) for t in s.tokens[k:end+1]))
        k = end+1
    return s.anchors(s.missing), close+1


def suite(s):
    """Match a literal test or describe header, including a shared nested example."""
    w = s.words
    require(s.right.startswith("({"))
    op, brace = s.stack[:2]
    require(op > 0 and brace == op+3 and w[op-1] in ("describe", "test_that")
            and r.text_literal(w[op+1:op+2]) and w[op+2] == ",")
    first = op-3 if op >= 3 and w[op-3:op-1] == ["testthat", "::"] else op-1
    require([t.text for t in r.lex(s.line(first))] == w[first:brace+1])
    if s.left:
        if s.left == "))})})":
            # Git may align the end of a removed example with a surviving end.
            # Check both closing pairs immediately before the shared header.
            require(w[first-4:first] == ["}", ")", "}", ")"]
                    and s.line(first-4) == s.line(first-2) == "})")
            k = s.missing[-1]+1
            while k < first:
                require(w[k:k+2] == ["describe", "("] and k+1 in s.pairs
                        and r.text_literal(w[k+2:k+3]) and w[k+3:k+5] == [",", "{"]
                        and s.pairs.get(k+4) == s.pairs[k+1]-1 and s.changed(s.tokens[k]))
                k = s.pairs[k+1]+1
            require(k == first)
            left = s.leading(s.missing[:2]), s.anchors(range(first-4, first))
        else:
            require(s.left in (")", "})") and s.missing == list(range(first)))
            left = s.leading(s.missing)
    else:
        left = ()
    return left, s.anchors(range(first, brace+1)), s.trailing(s.stack[2:])


def recover(a, b, at_top, hits):
    require((a.left, a.right) == (b.left, b.right))
    for s in (a, b):
        require(s.open_pipe is None)
        check_ends(s.words)
    require(bool(hits[0]) != bool(hits[1]))
    if not a.right:
        (x, i), (y, j) = appended(a), appended(b)
        require(x == y and (i == len(a.words)) != (j == len(b.words)))
        require(all(k >= start for start, found in zip((i, j), hits) for k in found))
        return "r-guarded-append"
    if a.right == "(" and not a.left:
        for s in (a, b):
            op, = s.stack
            require(op and s.words[op-1].startswith("expect_") and s.words[-1] in r.PIPES
                    and s.words[-2] == ")" and len(s.words) > op+4)
            guard_lines(s, 0, op-1)
        require(a.trailing(range(a.stack[0]-1, len(a.words))) ==
                b.trailing(range(b.stack[0]-1, len(b.words))))
        return "r-guarded-expectation"
    require(suite(a) == suite(b))
    for s, found in zip((a, b), hits):
        op, brace = s.stack[:2]
        if found and found[0] < op:
            require(at_top and s.words[op-1] == "test_that")
            guard_lines(s, 0, test_header(s, op))
        else:
            require(op in (1, 3) or s.left)
            require(all(k > brace for k in found))
    return "r-guarded-suite"


def unwrapped(hunk, removed):
    """Compare the entire changed statement with and without its handler."""
    def tokens(body, start, edits):
        require(edits and len(edits) == max(edits)-min(edits)+1)
        lines = body.split("\n")
        source = "\n".join(lines[min(edits)-start:max(edits)-start+1])
        ts, pairs = r.tokenize(source)
        return [t.text for t in ts], pairs

    a = tokens(hunk.old, hunk.old_start, hunk.removed)
    b = tokens(hunk.new, hunk.new_start, hunk.added)
    (w, pairs), (call, group) = (a, b) if removed else (b, a)
    require(len(call) > 2 and r.field_name(call[:1]) and call[1] == "(" and group.get(1) == len(call)-1)
    require(w[:2] == ["tryCatch", "("] and pairs.get(1) == len(w)-1)
    args, named = r.arguments(w, 2, len(w)-1, pairs)
    require(args == [tuple(call)] and list(named) == ["warning"])
    fn = named["warning"]
    require(len(fn) >= 9 and fn[:2] == ("function", "(") and fn[3] == ")"
            and (fn[2] == "..." or r.field_name(fn[2:3])))
    body = fn[4:]
    if body[0] == "{" and body[-1] == "}":
        body = body[1:-1]
    require(body[:4] == ("testthat", "::", "skip", "(") and body[-1] == ")")
    message = body[4:-1]
    require(r.text_literal(message) or (message[:2] == ("sprintf", "(")
            and r.text_literal(message[2:3]) and message[-1] == ")"
            and all(token == "," or r.field_name([token]) for token in message[3:-1])))
    return call[0]


def relocation(parts):
    """Pair a single warning handler moved from a caller to its helper.

    The Git heading corroborates two reciprocal wrapper edits. The changed
    scope still needs a human check. Never infer equivalence from counts alone.
    """
    if len(parts) > 64:
        return
    groups = [[(i, f) for i, p in enumerate(parts) for f in getattr(p, attr)
               if f.rule == "BSA-01"] for attr in ("before", "after")]
    if not all(len(g) == 1 for g in groups):
        return
    (i, old), (j, new) = groups[0][0], groups[1][0]
    a, b = parts[i], parts[j]
    if (i == j or old.key != ((),) or new.key != old.key or old.value != "always"
            or new.value != old.value or not a.method or not b.method or a.matches
            or len(b.matches) != 1 or b.matches[0][:2] != (None, new) or b.matches[0][2] or a.evidence or b.evidence or a.scope or b.scope):
        return
    try:
        helper = unwrapped(a.hunk, True)
        unwrapped(b.hunk, False)
        tokens, pairs = r.tokenize(b.hunk.heading + "\n}")
        w = [t.text for t in tokens]
        require(w[:4] == [helper, "<-", "function", "("] and pairs.get(3) == len(w)-3
                and w[-2:] == ["{", "}"])
        require(sum(p.hunk.heading == b.hunk.heading for p in parts) == 1)
        for x, y in zip(parts, parts[1:]):
            gap = y.hunk.old_start-x.hunk.old_start-x.hunk.old.count("\n")-1
            require(gap >= 0 and gap == y.hunk.new_start-x.hunk.new_start-x.hunk.new.count("\n")-1)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return
    b.matches = []
    b.evidence, b.peer_hunks = "warning-handler-transfer", (i,)
    b.handler_lines = old.start, new.start
