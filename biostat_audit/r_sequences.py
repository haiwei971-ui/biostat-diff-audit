"""Validate complete additions adjacent to clipped R tests and declarations."""
from . import r_boundaries, r_rules as r
from .r_edges import require


def test_runs(s):
    """Git may align the previous test close with the close of an inserted test."""
    require(s.left in ("})", ")})", "))})") and s.right in ("", "({"))
    w = s.words
    start, end = s.missing[-2:]
    require(start > 0 and end == start+1 and s.line(start) == "})" and s.line(end) == "})")
    require(s.tokens[start].start == s.source.rfind("\n", 0, s.tokens[start].start)+1)
    require(any(name.startswith("expect_") and i+1 in s.pairs for i, name in enumerate(w[:start])))
    leading = s.leading(s.missing[:-2])
    closes = [start]
    tail = ()
    i = end+1
    while i < len(w):
        first = i
        require(s.tokens[i].start == s.source.rfind("\n", 0, s.tokens[i].start)+1)
        if w[i:i+2] == ["testthat", "::"]:
            i += 2
        require(w[i:i+2] == ["test_that", "("] and r.text_literal(w[i+2:i+3]) is not None
                and w[i+3:i+5] == [",", "{"])
        if s.stack == [i+1, i+4]:
            tail = s.anchors(range(first, i+5))
            break
        require(i+1 in s.pairs and i+4 in s.pairs and s.changed(s.tokens[i]))
        close = s.pairs[i+4]
        require(s.pairs[i+1] == close+1 and s.line(close) == "})" and s.line(close+1) == "})")
        closes.append(close)
        i = close+2
    require(bool(s.stack) == bool(tail))
    common = [s.anchors([k, k+1]) for k in closes if not s.changed(s.tokens[k])]
    require(len(common) == 1)
    return (leading, common, tail), len(closes)


def check_ends(w):
    """Do not let a closing group mask a missing operand."""
    for prev, token in zip(w, w[1:]):
        if token in ("}", ")"):
            require(prev not in r.CONTINUE | r.PIPES | {"::", ":::", "^", ":"})


def control_tail(common, missing, tokens, pairs):
    """A complete top-level conditional can follow a shared run of closing braces."""
    require(missing == list(range(len(common))) and all(t.text == "}" for t in common))
    w = [t.text for t in tokens]
    require(w[:2] == ["if", "("] and pairs.get(1, 0) > 2)
    brace = pairs[1]+1
    require(w[brace:brace+1] == ["{"] and pairs[brace] == len(w)-1)
    check_ends(w)
    require(brace+1 < len(w)-1)
    return "{" * len(missing)


def test_groups(s):
    """A describe block with a nested example and unchanged titles."""
    require(not s.left and s.right == "({({")
    w = s.words
    headers = []
    for name, op, brace in zip(("describe", "it"), s.stack[::2], s.stack[1::2], strict=True):
        require(op >= 3 and w[op-3:op] == ["testthat", "::", name] and brace == op+3
                and r.text_literal(w[op+1:op+2]) is not None and w[op+2] == ",")
        headers.append(s.anchors(range(op-3, brace+1)))
    return headers


def method_list(s):
    """A complete named method, or a method tail followed by whole methods."""
    w = s.words
    require(not s.right and s.left in ("", "}", ")}", "}}}))") and len(w) >= 6)
    leading = ()
    if s.left == "}}}))":
        require(w[:4] == ["break", "}", "}", "}"] and s.missing[-2:] == [len(w)-2, len(w)-1])
        leading = s.leading([0, 1, 2])
        end, limit = 3, len(w)-2
    else:
        require(w[-1] == ",")
        limit = len(w)-1
        end = s.missing[-1] if s.left else -2
        if s.left:
            first = len(s.missing)-1
            require((not first or s.missing[0] == 0) and end > first+4 and w[first] in ("private", "self")
                    and w[first+1] == "$" and r.field_name(w[first+2:first+3]) and first+3 in s.pairs
                    and w[first+3] == "(")
            leading = s.leading([0] if first else range(4))
            if first:
                # After a hidden call only permit a sequence of whole member calls.
                i = first
                while i < end:
                    require(w[i] in ("private", "self") and w[i+1:i+2] == ["$"]
                            and r.field_name(w[i+2:i+3]) and w[i+3:i+4] == ["("] and i+3 in s.pairs)
                    i = s.pairs[i+3]+1
                require(i == end)
    require(w[limit-1] == "}")
    tail = s.trailing(range(limit-1, len(w)))
    names = set()
    while end < limit-1:
        if end >= 0:
            require(w[end+1] == "," and s.changed(s.tokens[end]))
        i = end+2
        require(r.field_name(w[i:i+1]) and w[i] not in names and w[i+1:i+4] == ["=", "function", "("]
                and i+3 in s.pairs)
        names.add(w[i])
        close = s.pairs[i+3]
        if close > i+4:
            s.fields(i+4, close, formal=True)
        require(w[close+1:close+2] == ["{"] and close+1 in s.pairs)
        if not s.left:
            leading = s.leading(range(i, close+2))
        else:
            require(s.changed(s.tokens[i]))
        end = s.pairs[close+1]
    require(end == limit-1)
    return leading, tail


def literal_rows(s):
    """A rectangular run of string/NA fields with both edge rows intact."""
    require(not s.left and not s.right)
    widths = set()
    for line in s.source.split("\n"):
        row = [t.text for t in r.lex(line)]
        require(len(row) >= 2 and len(row) % 2 == 0 and all(t == "," for t in row[1::2]))
        require(all(t == "NA" or r.text_literal([t]) is not None for t in row[::2]))
        widths.add(len(row))
        require(len(widths) == 1)
    width, = widths
    if width == 2:
        require(len(s.words) >= 8 and all(r.text_literal([t]) is not None for t in s.words[::2]))
        width = 4
    return width, s.leading(range(width)), s.trailing(range(len(s.words)-width, len(s.words)))


def commented_call(s):
    require(s.left == ")" and not s.right and r.field_name(s.words[:1]) and s.words[1:2] == ["("]
            and s.pairs.get(1) == len(s.words)-3 and s.words[-2:] == [")", ","])
    return s.words, s.leading([0, 1]), s.trailing([-3, -2, -1])


def preamble(a, b):
    """The first line of a file can anchor a sequence of complete test guards."""
    def guards(s):
        require(s.right == "(" and not s.left and s.open_pipe is None)
        op, = s.stack
        w = s.words
        require(op > 3 and w[op-3:op] == ["withr", "::", "with_options"]
                and w[op+1:op+3] == ["list", "("] and s.pairs.get(op+2) == len(w)-2 and w[-1] == ",")
        r_boundaries.guard_lines(s, 0, op-3)
        s.fields(op+3, len(w)-2)
        return s.trailing(range(op-3, len(w)))
    require(guards(a) == guards(b))
    return "r-guard-options", None


def conditional_call(s):
    brace, op = s.stack
    w = s.words
    cond = s.matched.get(brace-1)
    require(cond and w[cond-1] == "if" and op > brace+1 and r.field_name(w[op-1:op]))
    fixed = s.fields(op+1, len(w))
    require(len(fixed) >= 2 and s.tokens[-1].start >= s.stop)
    head = s.leading(range(cond-1, brace+1))
    if s.changed(s.tokens[op]):
        require(op == brace+2 and w[op-1].startswith("validate_"))
        return head, s.trailing(range(op+1, len(w)))
    return head, s.leading([op-1, op]), fixed


def callback(s):
    """An intact wrapper and namespaced call lead into a shared function argument."""
    outer, inner, brace = s.stack
    w = s.words
    require(outer > 0 and w[outer-1] in ("suppressWarnings", "suppressMessages")
            and inner == outer+4 and w[inner-2] == "::"
            and r.field_name(w[inner-3:inner-2]) and r.field_name(w[inner-1:inner]))
    op = s.matched.get(brace-1)
    require(op and op > inner+5 and w[op-4] == "," and r.field_name(w[op-3:op-2])
            and w[op-2:op] == ["=", "function"] and brace+1 < len(w))
    s.fields(inner+1, op-4)
    s.fields(op+1, brace-1, formal=True)
    return s.anchors(range(outer-1, inner+1)), s.trailing(range(op-3, brace+2))


def declarations(s):
    i = len(s.missing)
    require(s.left in ("", "}") and (not i or s.missing == [0]))
    names = s.functions(i)
    require(names and len(names) == len(set(names)) and (i or len(names) > 1))
    fields = []
    for _ in names:
        close = s.pairs[i+3]
        fields.append(r_boundaries.formal_names(s, i+4, close))
        i = s.pairs.get(close+1, len(s.words))+1
    require(s.stack[0] == close+1 and close+2 < len(s.words))
    return (s.leading(s.missing), names, s.trailing([-1])), fields


def branch(s):
    w = s.words
    brace, = s.stack
    require(not s.left and w[:2] == ["if", "("] and 1 in s.pairs)
    first = s.pairs[1]+1
    cond = s.matched.get(brace-1)
    require(w[first:first+1] == ["{"] and first in s.pairs and cond == s.pairs[first]+3
            and w[cond-2:cond] == ["else", "if"] and brace > cond+2 and brace+1 < len(w)
            and w[brace-2] not in r.CONTINUE | r.PIPES and s.changed(s.tokens[brace]))
    return s.leading(range(first+1)), s.trailing([-1])


def pipeline(s):
    end, op = s.missing[0], s.stack[0]
    w = s.words
    require(w[-1] in r.PIPES and w[-2] == ")" and len(w)-2 in s.matched
            and s.matched[len(w)-2] > op+1 and end > 1 and op > end+1
            and w[end-1] == ")" and end-1 in s.matched and r.field_name(w[op-1:op]))
    return s.leading([end-1, end]), s.trailing(range(op-1, len(w)))


def recognize(a, b):
    require((a.left, a.right) == (b.left, b.right) and a.open_pipe is None and b.open_pipe is None)
    for side in (a, b):
        check_ends(side.words)
    if a.left.endswith("})"):
        left, old = test_runs(a)
        right, new = test_runs(b)
        require(left == right and min(old, new) == 1 and old != new)
        return "r-adjacent-tests", None
    if not a.right:
        if a.left == ")":
            require(commented_call(a) == commented_call(b))
            return "r-commented-call", None
        if not a.left and r.text_literal(a.words[:1]) is not None:
            require(literal_rows(a) == literal_rows(b))
            return "r-literal-rows", None
        require(method_list(a) == method_list(b))
        return "r-method-list", None
    if a.left == ")" and a.right == "(":
        require(pipeline(a) == pipeline(b))
        return "r-pipe-tail", None
    if a.right == "{":
        if a.words[0] == "if":
            require(branch(a) == branch(b))
            return "r-conditional-branch", None
        left, old = declarations(a)
        right, new = declarations(b)
        require(left == right)
        for before, after in zip(old, new, strict=True):
            r_boundaries.check_formals(before, after)
        return "r-declarations", None
    require(not a.left)
    if a.right == "{(":
        require(conditional_call(a) == conditional_call(b))
        return "r-conditional-call", None
    if a.right == "(({":
        require(callback(a) == callback(b))
        return "r-callback", None
    require(test_groups(a) == test_groups(b))
    return "r-test-groups", None
