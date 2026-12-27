"""Recover visible test guards and assertions around paired test boundaries."""
import re

from . import r_rules as r
from .r_boundaries import guard_lines
from .r_edges import require
from .r_sequences import check_ends


def test_header(s, op):
    w = s.words
    require(op >= 1 and w[op-1:op+1] == ["test_that", "("] and w[op+2:op+4] == [",", "{"]
            and r.text_literal(w[op+1:op+2]) is not None)
    first = op-3 if op >= 3 and w[op-3:op-1] == ["testthat", "::"] else op-1
    require([t.text for t in r.lex(s.line(first))] == w[first:op+4])
    return first


def first_test(s):
    """A literal test header separates file guards from the first test setup."""
    require(not s.left and s.right.startswith("({(") and set(s.right[2:]) == {"("})
    op, brace, *inner = s.stack
    first = test_header(s, op)
    require(brace == op+3 and s.words[-1] == "(" and inner[-1] == len(s.words)-1)
    require(all(k and r.field_name(s.words[k-1:k]) for k in inner))
    guard_lines(s, 0, first)
    start = next((k for k in range(brace+1, inner[0]) if s.tokens[k].start >= s.stop), None)
    require(start is not None)
    guard_lines(s, brace+1, start)
    return s.anchors(range(first, brace+1)), s.trailing(range(start, len(s.words)))


def appended_test(s):
    """The previous test's close may be aligned with an inserted test's close."""
    require(s.left == ")})" and not s.right)
    end, brace, close = s.missing
    w = s.words
    require(end > 0 and brace+1 == close and s.line(brace) == "})" and s.line(end) == ")")
    s.fields(0, end)
    lead = s.leading(range(end+1))
    require(w[-2:] == ["}", ")"] and s.line(-1) == "})")
    tail = s.trailing([-2, -1])
    if close == len(w)-1:
        require(brace == end+1)
        return lead, tail, False
    require(all(s.changed(t) for t in s.tokens[end+1:-2]))
    op = s.matched.get(len(w)-1)
    require(op and test_header(s, op) == close+1 and s.pairs.get(op+3) == len(w)-2)
    require(brace > end+1 and len(w) > op+6)
    return lead, tail, True


def extension(a, b, at_top):
    for s in (a, b):
        check_ends(s.words)
        require(s.open_pipe is None)
    if at_top:
        require(first_test(a) == first_test(b))
        return "r-test-preamble", None
    x, y = appended_test(a), appended_test(b)
    require(x[:2] == y[:2] and x[2] != y[2])
    return "r-test-extension", None


def setup(s):
    """A qualified binding or a literal dependency list above the first test."""
    require(not s.left and s.right in ("({", "({("))
    op, brace = s.stack[:2]
    first = test_header(s, op)
    require(brace == op+3 and first and all(s.changed(t) for t in s.tokens[:first]))
    w = s.words[:first]
    tail = s.trailing(range(first, len(s.words)))
    if s.right == "({(":
        require(s.words[brace+2:brace+3] == ["<-"] and s.stack[-1] == brace+4)
        bindings = []
        i = 0
        while i < first:
            require(r.field_name(w[i:i+1]) and w[i+1:i+2] == ["<-"])
            name = w[i]
            i += 2
            if w[i+1:i+2] == ["::"]:
                require(r.field_name(w[i:i+1]))
                i += 2
            require(r.field_name(w[i:i+1]))
            bindings.append((name, w[i]))
            i += 1
        require(len(bindings) == len(set(bindings)) >= 2)
        return tail, bindings
    require(first == len(s.words)-5 and w[0] in ("skip_if_not", "skip_if_pkg_not_installed")
            and s.pairs.get(1) == first-1 and "c" in w)
    i = w.index("c")+1
    require(i in s.pairs and w[i] == "(")
    values = w[i+1:s.pairs[i]]
    require(len(values) >= 3 and len(values) % 2 == 1 and all(v == "," for v in values[1::2])
            and all(r.text_literal([v]) for v in values[::2]))
    return tail, values


def numbered(s):
    """Check the final open test separately from complete neighboring tests."""
    require(s.left in ("", "})", ")})") and s.right.startswith("({"))
    op, brace = s.stack[:2]
    first = test_header(s, op)
    require(brace == op+3 and s.changed(s.tokens[op]) and len(s.words) >= brace+5)
    begin = s.missing[-1]+1 if s.missing else 0
    lead = s.leading(range(begin))
    if s.missing:
        require(s.line(begin-1) == "})")
    while begin < first:
        k = begin+1
        require(test_header(s, k) == begin and k in s.pairs and s.pairs.get(k+3) == s.pairs[k]-1)
        begin = s.pairs[k]+1
    require(begin == first)
    return s.words[op+1], lead, s.trailing(range(brace+1, len(s.words)))


def split_assertion(s):
    """A shared assertion tail can be carried into an additional test."""
    w = s.words
    require((s.left, s.right) in ((")", "("), (")})", "({(")))
    end, last = s.missing[0], s.stack[-1]
    require(end > 0 and w[end+1:end+3] == ["expect_equal", "("] and w[last-1] == "expect_equal"
            and w[-1] == "," and "tolerance" not in w[last+1:])
    if len(s.stack) > 1:
        op = s.stack[0]
        require(test_header(s, op) == s.missing[-1]+1 and s.line(s.missing[-1]) == "})"
                and s.stack[1] == op+3 and s.changed(s.tokens[op]))
    return s.leading(range(end+2)), s.trailing(range(last-1, len(w)))


def sequence(a, b, at_top):
    for s in (a, b):
        require(s.open_pipe is None)
        check_ends(s.words)
    if at_top:
        require(setup(a) == setup(b))
        return "r-test-bindings", None
    if {a.right, b.right} == {"(", "({("}:
        require(split_assertion(a) == split_assertion(b))
        return "r-test-split", None
    require(a.left == b.left and a.right == b.right)
    old, new = numbered(a), numbered(b)
    require(old[0] != new[0] and old[1:] == new[1:])
    if re.sub(r"\d+", "#", old[0]) != re.sub(r"\d+", "#", new[0]):
        # A free-form title edit needs an unchanged guard and a setup assignment.
        body = a.words[a.stack[1]+1:]
        require(a.left == "})" and a.right == "({" and body[0] == "skip" and "<-" in body
                and r.text_literal(body[2:3]) and body[3:4] == [")"])
    return "r-test-series", None


def recover(a, b, at_top):
    try:
        return extension(a, b, at_top)
    except SyntaxError:
        return sequence(a, b, at_top)
