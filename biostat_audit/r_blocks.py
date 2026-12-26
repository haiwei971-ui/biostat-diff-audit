"""Check both edges of cropped declarations, calls and control-flow blocks."""
from . import r_rules as r, r_boundaries
from .r_edges import require
from .r_sequences import check_ends


def condition(s, brace):
    op = s.matched.get(brace-1)
    require(op and s.words[op-1] == "if" and op+2 < brace)
    return op-1


def conditional(s):
    """A shared condition or branch body must anchor the changed block."""
    w = s.words
    if s.left == ")}":
        end, close = s.missing
        require(close == end+1 and w[close:close+4] == ["}", "else", "if", "("] and close+3 in s.pairs)
        require(len(s.fields(0, end)) >= 2)
        first = s.pairs[close+3]+1
        last = s.stack[0]
        require(w[first:first+1] == ["{"] and s.pairs.get(first) == last-2 and w[last-1] == "else"
                and last+1 < len(w) and s.changed(s.tokens[close]))
        return s.leading(range(end+1)), s.trailing(range(first+1, len(w)))
    require(not s.left and s.right == "{{")
    outer, inner = s.stack
    start = condition(s, outer)
    require(start and condition(s, inner) == outer+1 and s.changed(s.tokens[outer]))
    return s.leading([0]), s.trailing(range(outer+1, len(w)))


def pipe(s):
    """An intact pipeline tail after the edits, or an assigned member inside a function."""
    w = s.words
    require(w[-1] in r.PIPES and not s.left)
    if s.right:
        require(s.right == "{" and len(s.functions(0)) == 1 and len(w) >= 9)
        require(w[-5] == "<-" and w[-3] == "$" and all(r.field_name([w[k]]) for k in (-4, -2)))
        end = s.stack[0]-1
        fixed = s.fields(4, end, formal=True)
        require(len(fixed) >= 2)
        return s.leading(range(4)), fixed, s.anchors([end, end+1]), s.trailing(range(len(w)-5, len(w)))
    require(len(w) > 8 and len(w)-2 in s.matched and w[-2] == ")")
    op = s.matched[len(w)-2]
    require(op > 5 and r.field_name(w[op-1:op]) and w[op-2] == "::" and r.field_name(w[op-3:op-2])
            and w[op-4] in r.PIPES and op-5 in s.matched)
    return s.leading([0]), s.trailing(range(op-5, len(w)))


def declarations(s):
    """Follow complete top-level definitions into a final clipped declaration."""
    w = s.words
    start = s.missing[-1]+1 if s.missing else 0
    names = s.functions(start)
    require(names and len(set(names)) == len(names))
    pos = start
    formals = []
    for _ in names:
        end = s.pairs[pos+3]
        formals.append(r_boundaries.formal_names(s, pos+4, end))
        pos = s.pairs.get(end+1, len(w))+1
    brace = s.stack[0]
    require(brace == end+1 and brace+1 < len(w))
    if s.right == "{":
        require(not s.left and len(names) == 1 and s.changed(s.tokens[0]) and s.start > 0)
        edges = s.trailing([-1])
    elif s.right == "{{":
        require(not s.left and len(names) > 1 and w[s.stack[1]-1] == "else")
        edges = s.leading(range(4)), s.trailing([s.stack[1]-1, s.stack[1], -1])
    else:
        op = s.stack[1]
        require(s.right == "{(" and op > brace+1 and r.field_name(w[op-1:op]))
        if s.left:
            require(s.left == "}" and start > 1 and s.line(start-1) == "}" and op > brace+3
                    and w[op-3:op-1] == ["vctrs", "::"] and w[op-1] in ("new_vctr", "new_rcrd")
                    and s.changed(s.tokens[op]) and len(s.fields(op+1, len(w))) >= 2)
            edges = s.leading([0]), s.anchors([start-1]), s.trailing(range(op+1, len(w)))
        elif len(names) > 1:
            s.fields(op+1, len(w)-(w[-1] == ","))
            edges = s.trailing(range(op-1, len(w)))
        else:
            require(len(s.fields(op+1, len(w))) >= 3)
            edges = s.leading(range(brace+1)), s.anchors([op-1, op]), s.trailing([-1])
    return (names, edges), formals


def helper(s):
    """Check a new complete helper between a clipped call and an unchanged function."""
    w = s.words
    require(s.missing == [0, 1] and w[:2] == [")", "}"] and s.line(1) == "}")
    names = s.functions(2)
    require(len(names) in (1, 2))
    brace, inner, call = s.stack
    i = s.matched.get(brace-1)
    require(i and i >= 5 and condition(s, inner) == brace+1 and call > inner+1)
    prior = i-4
    require(prior == s.pairs.get(s.pairs[5]+1, 1) and s.line(prior) == "}")
    fixed = [pos for pos in {1, prior} if not s.changed(s.tokens[pos])]
    require(len(fixed) == 1)
    anchors = (s.leading([0]), s.anchors(fixed), s.anchors(range(prior+1, brace+1)),
               s.trailing(range(inner+1, len(w))))
    return anchors, len(names)


def method(s):
    w = s.words
    end, = s.missing
    outer, inner, call = s.stack
    i = end+2
    require(w[end+1] == "," and r.field_name(w[i:i+1]) and w[i+1:i+4] == ["=", "function", "("]
            and s.pairs.get(i+3) == outer-1 and s.changed(s.tokens[outer])
            and w[outer+2:inner] == ["<-", "function", "(", ")"] and r.field_name(w[outer+1:outer+2])
            and w[inner+1:call] == [".Call"] and len(s.fields(call+1, len(w))) >= 3)
    s.fields(i+4, outer-1, formal=True)
    return (s.leading(range(i)), w[i], s.anchors(range(outer+1, call+1)),
            s.trailing([-1])), r_boundaries.formal_names(s, i+4, outer-1)


def qualified_call(s):
    brace, op = s.stack
    w = s.words
    condition(s, brace)
    require(op == brace+4 and w[op-3:op-1] == ["lifecycle", "::"]
            and w[op-1] in ("deprecate_warn", "deprecate_soft", "deprecate_stop") and s.changed(s.tokens[op])
            and len(s.fields(op+1, len(w))) >= 2)
    return s.leading([brace]), s.trailing(range(op+1, len(w)))


def handlers(s):
    w = s.words
    start, end = s.missing
    require(start == 0 and w[:3] == ["}", "else", "{"] and 2 in s.pairs
            and w[end+1:end+3] == ["invisible", "("] and s.pairs.get(end+2) == len(w)-1)
    close = s.pairs[2]
    require(w[close+1] == ",")
    s.fields(close+2, end)
    args, named = r.arguments(w, close+2, end, s.pairs)
    require(not args and named and all(len(v) == 5 and v[:2] == ("function", "(")
                                      and r.field_name(v[2:3]) and v[3:] == (")", "NULL") for v in named.values()))
    return s.leading(range(close+2)), s.trailing(range(end, len(w)))


def recognize(a, b):
    require((a.left, a.right) == (b.left, b.right) and a.open_pipe is None and b.open_pipe is None)
    check_ends(a.words)
    check_ends(b.words)
    shape = a.left, a.right
    if a.words[-1] in r.PIPES or b.words[-1] in r.PIPES:
        require(pipe(a) == pipe(b))
        return "r-pipe-tail", None
    if shape == (")", "("):
        require(text_vectors(a) == text_vectors(b))
        return "r-text-vectors", None
    if shape == ("})", ""):
        require(handlers(a) == handlers(b))
        return "r-handlers", None
    if shape == (")}", "{{("):
        left, x = helper(a)
        right, y = helper(b)
        require(x != y and left == right)
        return "r-helper", None
    if shape == ("}", "{{("):
        left, x = method(a)
        right, y = method(b)
        require(left == right)
        r_boundaries.check_formals(x, y)
        return "r-nested-method", None
    if shape == ("", "{") and a.stack == b.stack == [0]:
        require(a.words[1:3] == b.words[1:3] == ["check_installed", "("] and 2 in a.pairs and 2 in b.pairs
                and a.leading([0, 1, 2]) == b.leading([0, 1, 2])
                and a.trailing([a.pairs[2], -1]) == b.trailing([b.pairs[2], -1]))
        return "r-install-check", None
    if shape == ("", "{(") and a.words[a.stack[0]-1] == ")" and a.stack[0]-1 in a.matched:
        if a.words[a.matched[a.stack[0]-1]-1] == "if":
            require(qualified_call(a) == qualified_call(b))
            return "r-lifecycle", None
    if shape == (")}", "{") or (shape == ("", "{{") and a.words[1:4] != ["<-", "function", "("]):
        require(conditional(a) == conditional(b))
        return "r-branch-chain", None
    require(a.left in ("", "}") and a.right in ("{", "{{", "{("))
    left, old = declarations(a)
    right, new = declarations(b)
    require(left == right)
    for x, y in zip(old, new, strict=True):
        r_boundaries.check_formals(x, y)
    return "r-function-chain", None


def forwarded(s):
    """Nested call followed by unchanged outer fields, each forwarded by name."""
    w = s.words
    require(s.left == ")" and not s.right and w[-1] == "," and w[1:2] == [","] and r.field_name(w[:1]))
    end, = s.missing
    require(w[end+1:end+2] == [","] and len(s.fields(0, end)) >= 3
            and len(s.fields(end+2, len(w)-1)) >= 2)
    for first, stop in ((2, end), (end+2, len(w)-1)):
        args, named = r.arguments(w, first, stop, s.pairs)
        require(not args and named and all(r.field_name([k]) and v == (k,) for k, v in named.items()))
    return s.leading([0, 1]), s.fields(0, end), s.trailing(range(end, len(w)))


def text_vectors(s):
    """Two literal vectors in a row with an unchanged name and c() boundary."""
    require(s.left == ")" and s.right == "(" and s.words[-1] == ",")
    end, = s.missing
    op, = s.stack
    w = s.words
    require(op == end+5 and w[end+1] == "," and r.field_name(w[end+2:end+3]) and w[end+3:op] == ["=", "c"])
    for part in (w[:end], w[op+1:-1]):
        require(len(part) >= 5 and len(part) % 2 == 1 and all(t == "," for t in part[1::2])
                and all(r.text_literal([t]) is not None for t in part[::2]))
    return s.leading([0, 1, 2]), s.anchors(range(end, op+1)), s.trailing([-4, -3, -2, -1])
