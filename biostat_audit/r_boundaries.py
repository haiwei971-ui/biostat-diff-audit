"""Paired checks for clipped test and function bodies in R patches."""
from . import r_rules as r
from .r_edges import require


def guard_lines(s, start, end):
    """Accept complete, separate testthat environment guards, never a wrapper."""
    w = s.words
    calls = []
    i = start
    while i < end:
        first = i
        if w[i:i+2] == ["testthat", "::"]:
            i += 2
        require(i+1 < end and w[i] in r.ENVIRONMENT and w[i+1] == "(" and i+1 in s.pairs)
        close = s.pairs[i+1]
        require(close < end and [t.text for t in r.lex(s.line(first))] == w[first:close+1])
        if close > i+2:
            s.fields(i+2, close)
        if w[i] == "skip_if_not_installed":
            require(close > i+2)
        calls.append(first)
        i = close+1
    return calls


def guarded_test(s, at_top):
    """The actual file start can anchor skip calls even with zero leading lines."""
    require(s.right == "({" and s.left == ("" if at_top else "})"))
    require(s.open_pipe is None)
    w = s.words
    start = 0
    if not at_top:
        require(s.missing == [0, 1] and s.line(0) == "})")
        s.leading(s.missing)
        start = 2
    op, brace = s.stack
    require(op > start and brace == op+3 and w[op-1] == "test_that" and w[op+2] == ","
            and r.text_literal(w[op+1:op+2]) is not None)
    header = op-3 if op >= 3 and w[op-3:op-1] == ["testthat", "::"] else op-1
    require(header >= start and [t.text for t in r.lex(s.line(header))] == w[header:brace+1])
    guards = guard_lines(s, start, header)
    tail = guard_lines(s, brace+1, len(w))
    if s.changed(s.tokens[op]):
        # A literal title edit alone may precede an unchanged guard sequence.
        require(not guards and len(tail) >= 2)
        return "title", w[header:op+1], s.trailing(range(brace+1, len(w)))
    require(at_top and s.tokens[op].start >= s.stop)
    return "preamble", s.trailing(range(header, len(w)))


def test_boundary(a, b, at_top):
    require(guarded_test(a, at_top) == guarded_test(b, at_top))
    return "r-test-guards", None


def formal_names(s, i, end):
    fields = []
    while i < end:
        fields.append(s.words[i])
        while i < end and s.words[i] != ",":
            i = s.pairs.get(i, i)+1
        i += 1
    require(len(fields) >= 2)
    return fields


def check_formals(before, after):
    common = set(before) & set(after)
    require(len(common) >= 2 and [x for x in before if x in common] == [x for x in after if x in common])


def nested_function(s):
    """Require a whole named signature and stable inner control or call edges."""
    require(s.left in ("", "}") and s.right.startswith("{") and len(s.stack) > 1)
    start = s.missing[0]+1 if s.left else 0
    require(len(s.functions(start)) == 1 and s.pairs[start+3]+1 == s.stack[0])
    end = s.stack[0]-1
    fields = formal_names(s, start+4, end)
    edges = []
    for op in s.stack[1:]:
        w = s.words
        if w[op] == "(":
            require(op > 0 and r.field_name(w[op-1:op]))
            edges.append(s.trailing([op-1, op]))
        else:
            require(w[op] == "{")
            if w[op-1] == "else":
                edges.append(s.anchors([op-1, op]))
            else:
                paren = s.matched.get(op-1)
                require(paren and w[paren-1] in ("for", "if", "while"))
                edges.append(s.anchors(range(paren-1, op+1)))
    return (s.leading(s.missing), s.words[start], edges), fields


def reflow(s):
    """Token-identical edits inside selected visible wrappers. Keep line coordinates."""
    w = s.words
    anchors = s.leading(s.missing)
    require(s.left in ("", "}", "})", ")") and s.stack)
    start = s.stack[0]
    if s.right == "(({":
        require(start > 0 and s.stack == [start, start+2, start+3]
                and w[start-1:start+4] == ["suppressWarnings", "(", "suppressMessages", "(", "{"])
        return anchors, s.leading(range(start-1, start+4))
    if s.right == "{(":
        op = s.matched.get(start-1)
        require(op and w[op-1] == "if" and op-1 == (s.missing[-1]+1 if s.left else 0))
    elif s.right.startswith("({"):
        require(start and w[start-1] == "test_that" and s.stack[1] == start+3
                and r.text_literal(w[start+1:start+2]) is not None and w[start+2] == ",")
        require(w[start-1:start+4] == [t.text for t in r.lex(s.line(start))])
    else:
        require(s.right == "(" and start > 0 and w[start-1] == "expect_snapshot")
        return anchors, s.leading([start-1, start])
    tail = [i for i in s.stack if i > start and w[i] == "("]
    require(tail and len(tail) == len(s.stack) - (2 if s.right.startswith("({") else 1))
    return anchors, s.trailing([idx for i in tail for idx in (i-1, i)])


def pipe_chain(s):
    """Only migrate operators feeding a shared, cropped namespaced verb."""
    w = s.words
    i = s.open_pipe
    require(i is not None and i > 0 and (s.left, s.right) in (("", "("), (")", "{(")))
    if s.left:
        require(s.missing == [0] and s.stack[0] == 1)
        s.leading([0, 1])
    op = s.stack[-1]
    require(op == i+4 and w[i+2] == "::" and r.field_name(w[i+1:i+2]) and r.field_name(w[i+3:op]))
    end = len(w) - (w[-1] == ",")
    require(len(s.fields(op+1, end)) >= 2)
    return s.anchors(s.missing+s.stack), s.trailing(range(i+1, len(w)))


def snapshot_pipe(s):
    """A changed pipeline source with an intact target in an open snapshot."""
    w = s.words
    i = s.open_pipe
    require(not s.left and s.right.startswith("({((") and set(s.right[2:]) == {"("})
    op, brace, snapshot, target = s.stack[:4]
    require(i is not None and i > 0 and i-1 in s.matched and w[i-1] == ")" and target == i+2)
    require(op > 0 and brace == op+3 and w[op-1] == "test_that" and w[op+2] == ","
            and r.text_literal(w[op+1:op+2]) is not None and w[snapshot-1] == "expect_snapshot")
    head = s.matched[i-1]
    require(head == snapshot+2 and r.field_name(w[head-1:head]))
    require(all(r.field_name(w[j-1:j]) for j in s.stack[3:]))
    return s.leading(range(op-1, brace+1)), s.anchors([snapshot-1, snapshot]), s.trailing(range(i+1, len(w)))


def literal_vector(s):
    """A visible c() of text literals after a shared first argument."""
    w = s.words
    require(not s.left and s.right == "(" and s.stack == [3] and r.field_name(w[:1])
            and w[1:4] == [",", "c", "("])
    end = len(w)-(w[-1] == ",")
    require(end >= 9 and end % 2 == 1)
    require(all(r.text_literal(w[i:i+1]) is not None for i in range(4, end, 2)))
    require(all(w[i] == "," for i in range(5, end, 2)))
    require(len(s.fields(4, end)) >= 3)
    return s.leading(range(5)), s.trailing([end-1])


def snapshot_wrapper(s):
    """Compare a cropped expectation with a snapshot of the same pipeline."""
    require(s.left in ("", ")") and s.right == "((")
    w = s.words
    outer, inner = s.stack
    require(outer > 0 and s.changed(s.tokens[outer]))
    require(outer < 2 or w[outer-2] not in ("::", ":::", "$", "@"))
    require([t.text for t in r.lex(s.line(outer))] == w[outer-1:outer+1])
    name = w[outer-1]
    require(name in ("expect_message", "expect_error", "expect_snapshot"))
    start = outer+1
    if name == "expect_snapshot":
        if w[start:start+4] == ["error", "=", "TRUE", ","]:
            start += 4
            name = "expect_error"
        else:
            name = "expect_message"
        require(w[start:start+2] == ["transform", "="] and r.field_name(w[start+2:start+3])
                and w[start+3:start+4] == [","])
        start += 4
    require(start+1 in s.pairs and w[start+1] == "(" and r.field_name(w[start:start+1])
            and s.pairs[start+1]+3 == inner and w[inner-2] in r.PIPES and r.field_name(w[inner-1:inner]))
    require(s.fields(inner+1, len(w)-(w[-1] == ",")))
    return name, s.leading(range(outer-1)), s.trailing(range(start, len(w)))


def outer_option(s):
    """A shared inner argument list followed by an outer logical option."""
    w = s.words
    require(not s.right and s.left in ("))", "))})"))
    first, last = s.missing[:2]
    require(len(s.fields(0, first)) >= 2 and s.missing[1:] == list(range(last, len(w))))
    if s.left.endswith("})"):
        require(s.line(-1) == "})")
    end = first+1
    if end < last and w[end] in r.PIPES:
        require(r.field_name(w[end+1:end+2]) and w[end+2:end+4] == ["(", ")"])
        end += 4
    option = w[end:last]
    require(not option or (option[:3] == [",", "ignore_attr", "="] and option[3:] in (["TRUE"], ["FALSE"])))
    require(s.line(end-1).endswith(")," if option else ")"))
    return (s.leading(range(first)), w[first:end], s.trailing(s.missing[1:])), option


def assignment_tail(s):
    require(not s.left and not s.right and s.open_pipe is None)
    w = s.words
    require(len(w) >= 4 and w[-1] == "<-" and r.field_name(w[-2:-1]) and w[-3] in (")", "}"))
    require([t.text for t in r.lex(s.line(-1))] == w[-2:])
    require(1 in s.pairs and w[1] == "(" and r.field_name(w[:1]))
    return s.leading(range(s.pairs[1]+1)), s.trailing([-2, -1])


def recognize(a, b, *, at_top):
    require((a.left, a.right) == (b.left, b.right))
    if not a.left and not a.right:
        require(assignment_tail(a) == assignment_tail(b))
        return "r-assignment-tail", None
    if a.right == "({" and a.left in ("", "})"):
        return test_boundary(a, b, at_top)
    if a.open_pipe is not None or b.open_pipe is not None:
        if a.right.startswith("({"):
            require(snapshot_pipe(a) == snapshot_pipe(b))
            return "r-snapshot-pipe", None
        require(len(a.words) == len(b.words) and a.words != b.words)
        require(all(x == y or {x, y} == r.PIPES for x, y in zip(a.words, b.words)))
        require(pipe_chain(a) == pipe_chain(b))
        return "r-pipe-migration", None
    start = a.missing[-1]+1 if a.left else 0
    declaration = a.words[start+1:start+4] == ["<-", "function", "("]
    if (not declaration and a.words == b.words and a.stack == b.stack
            and a.right in ("(({", "{(", "({((", "(")):
        require(reflow(a) == reflow(b))
        return "r-wrapper-reflow", None
    if a.right.startswith("{") and len(a.stack) > 1:
        left, before = nested_function(a)
        right, after = nested_function(b)
        require(left == right)
        check_formals(before, after)
        return "r-nested-function", None
    if a.right == "((":
        require(snapshot_wrapper(a) == snapshot_wrapper(b))
        return "r-snapshot-wrapper", None
    if a.left.startswith("))"):
        x, old = outer_option(a)
        y, new = outer_option(b)
        require(x == y and old != new)
        return "r-outer-option", "Changed comparison option. Verify the enclosing call"
    require(not at_top and literal_vector(a) == literal_vector(b))
    return "r-literal-vector", None
