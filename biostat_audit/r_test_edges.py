"""Paired checks for clipped testthat calls and test sequences."""
from . import r_rules as r
from .r_edges import require
from .r_sequences import check_ends

# These helpers can anchor the test boundary. They are not additional rules.
GUARDS = r.ENVIRONMENT | {"skip_if_offline", "skip_if_not_or_load_if_installed"}


def header(s, op):
    w = s.words
    require(op > 0 and w[op-1:op+1] == ["test_that", "("] and w[op+2:op+4] == [",", "{"]
            and r.text_literal(w[op+1:op+2]) is not None)
    require([t.text for t in r.lex(s.line(op-1))] == w[op-1:op+4])
    return w[op+1]


def test_body(s, i):
    """Require whole guards or assertions and compare their shared anchors."""
    fixed = []
    w = s.words
    while i < len(w):
        name = w[i]
        require((name in GUARDS or name.startswith("expect_")) and w[i+1:i+2] == ["("] and i+1 in s.pairs)
        end = s.pairs[i+1]
        pos = s.tokens[i].start
        require(not s.source[s.source.rfind("\n", 0, pos)+1:pos].strip())
        if s.changed(s.tokens[i]):
            require(name in GUARDS and all(s.changed(t) for t in s.tokens[i:end+1]))
            if end > i+2:
                s.fields(i+2, end)
            else:
                require(name not in ("skip_if_not_installed", "skip_if_not_or_load_if_installed"))
        else:
            fixed.append(s.trailing(range(i, end+1)))
        i = end+1
    return fixed


def renamed(s, at_top):
    """Recognize a renamed literal title through matching calls in the body."""
    require(s.right in ("({", "({({"))
    require(not s.left if at_top else s.left in ("})", ")))})"))
    op, brace = s.stack[:2]
    title = header(s, op)
    require(s.changed(s.tokens[op]) and brace == op+3)
    prior = ()
    if at_top:
        require(op == 1)
    else:
        close, end = s.missing[-2:]
        require(s.line(close) == "})" and close+1 == end == op-2)
        prior = s.anchors([close, end])
        if s.left == ")))})":
            first, second, third = s.missing[:3]
            require((first, second) == (0, 1) and s.words[2] == "," and s.words[third-3:third-1] == ["tolerance", "="])
            s.fields(3, third)
            prior += s.leading(range(third+1))
        elif close:
            require(s.right == "({({" and s.words[0] == "expect_snapshot" and s.pairs.get(1) == close-1)
            prior += s.leading(range(close))
    nested = ()
    if s.right == "({({":
        call, bracket = s.stack[2:]
        require(s.words[call-1] == "expect_snapshot" and s.changed(s.tokens[call])
                and s.words[call+1:bracket] in ([], ["error", "=", "TRUE", ","]))
        nested = s.anchors(range(brace+1, call-1))
        brace = bracket
    fixed = test_body(s, brace+1)
    require(len(fixed) >= 2 or (at_top and fixed and fixed[0][0][2] == "expect_snapshot"))
    return title, (prior, nested, fixed)


def moved_setup(s):
    """A complete test and the following clipped test retain both titles."""
    require(s.left == "})" and s.right == "({" and s.missing == [0, 1])
    w = s.words
    last, brace = s.stack
    headers = [i+1 for i, t in enumerate(w) if t == "test_that"]
    require(len(headers) == 2 and headers[-1] == last and brace == last+3)
    first = headers[0]
    names = header(s, first), header(s, last)
    require(first in s.pairs and first+3 in s.pairs and s.pairs[first] == s.pairs[first+3]+1
            and names[0] != names[1])
    inner = s.pairs[first]
    require(s.line(inner) == "})" and s.line(0) == "})")
    assertions = [i for i, name in enumerate(w) if name.startswith("expect_") and i+1 in s.pairs
                  and not s.changed(s.tokens[i])]
    require(sum(first < i < inner for i in assertions) >= 2 and sum(i > brace for i in assertions) >= 2)
    return (names, s.leading([0, 1]), s.anchors([inner-1, inner, last, brace, *assertions])), first-1


def wrapper(s):
    require(not s.left and s.right == "(({")
    outer, op, brace = s.stack
    require(outer == 3 and s.words[:outer] == ["withr", "::", "with_environment"]
            and s.words[outer+1:op-1] == ["new.env", "(", ")", ","] and brace == op+3)
    header(s, op)
    require(brace+1 < len(s.words))
    return s.leading(range(brace+1)), s.trailing([-1])


def snapshot(s):
    require(s.left == "})" and s.right == "({" and s.missing == [0, 1])
    op, brace = s.stack
    w = s.words
    require(op == 3 and w[2:brace] == ["expect_snapshot", "(", "error", "=", "TRUE", ","]
            and r.field_name(w[brace+1:brace+2]) and s.pairs.get(brace+2) == len(w)-1)
    return s.leading(range(brace+3)), s.trailing([-1])


def appended(s):
    """A shared nested close can align with a new test's two final closes."""
    require(s.left == "})})" and not s.right and s.words[:3] == ["(", "expect_error", "("])
    require(s.missing == list(range(s.missing[0], s.missing[0]+4)) and s.pairs.get(0) == s.pairs.get(2, -2)+1)
    pos = s.missing[-1]+1
    if pos < len(s.words):
        require(header(s, pos+1) and s.pairs.get(pos+1) == len(s.words)-1
                and s.pairs.get(pos+4) == len(s.words)-2 and s.changed(s.tokens[pos])
                and all(s.changed(s.tokens[k]) for k in s.missing))
    require(s.words[-4:] == ["}", ")", "}", ")"] and s.line(-1) == s.line(-3) == "})")
    return s.leading(range(s.pairs[0]+1)), s.trailing([-4, -3, -2, -1])


def recognize(a, b, at_top):
    require((a.left, a.right) == (b.left, b.right) and a.open_pipe is None and b.open_pipe is None)
    check_ends(a.words)
    check_ends(b.words)
    if a.right == "(({":
        require(wrapper(a) == wrapper(b))
        return "r-test-environment", None
    if a.right in ("({", "({({"):
        if a.words[a.stack[0]-1] == "expect_snapshot":
            require(snapshot(a) == snapshot(b) and len(a.words) == len(b.words)
                    and all(x == y or {x, y} == r.PIPES for x, y in zip(a.words, b.words)))
            return "r-snapshot-pipe", None
        if a.changed(a.tokens[a.stack[0]]):
            old, left = renamed(a, at_top)
            new, right = renamed(b, at_top)
            require(old != new and left == right)
            return "r-test-title", None
        left, old = moved_setup(a)
        right, new = moved_setup(b)
        require(left == right and min(old, new) == 2 and old != new)
        return "r-test-setup", None
    if a.left == "})})" and not a.right:
        if a.words == b.words:
            require(a.leading(a.missing[:2]) == b.leading(b.missing[:2])
                    and a.trailing(a.missing[-2:]) == b.trailing(b.missing[-2:]))
            return "r-snapshot-reflow", None
        require(appended(a) == appended(b))
        return "r-test-append", None
    if a.left == ")" and not a.right and a.words[:2] == ["as.data.frame", "("]:
        require(a.words == b.words and a.anchors(a.missing) == b.anchors(b.missing)
                and a.leading([0, 1]) == b.leading([0, 1]) and a.trailing([-1]) == b.trailing([-1]))
        return "r-argument-reflow", None
    require(a.left == ")})" and not a.right)
    for s in (a, b):
        end = s.missing[0]
        require(s.missing == [len(s.words)-3, len(s.words)-2, len(s.words)-1] and s.line(-1) == "})")
        require(len(s.fields(0, end)) >= 3)
    require(a.trailing(a.missing) == b.trailing(b.missing)
            and a.fields(0, a.missing[0]) == b.fields(0, b.missing[0]))
    return "r-test-arguments", "Enclosing test call outside this hunk. Check the changed arguments"
