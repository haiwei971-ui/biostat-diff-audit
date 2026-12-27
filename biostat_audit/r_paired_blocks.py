"""Pair edited block headers with the visible statements on either side."""
from . import r_rules as r
from .r_edges import require


def owner(s, brace):
    op = s.matched.get(brace-1)
    require(op and s.words[op] == "(")
    return s.words[op-1], op


def declaration(s):
    """Read complete formal lists on a named, cropped definition."""
    w = s.words
    brace = s.stack[0]
    kind, op = owner(s, brace)
    require(kind == "function" and op >= 3 and w[op-2] == "<-" and r.field_name(w[op-3:op-2]))
    start = op-3
    require(s.tokens[start].start == s.source.rfind("\n", 0, s.tokens[start].start)+1)
    names = s.functions((s.missing[-1]+1) if s.missing else 0)
    require(names and len(names) == len(set(names)))
    fields = []
    k = op+1
    while k < brace-1:
        fields.append(w[k])
        while k < brace-1 and w[k] != ",":
            k = s.pairs.get(k, k)+1
        k += 1
    require(len(fields) == len(set(fields)))
    return names, fields


def signatures(a, b):
    """The matching definition must carry the same formal names or add options."""
    (u, x), (v, y) = declaration(a), declaration(b)
    if a.right == "{({":
        # Refactoring a family of functions into a shared closure.
        require(u[0] == v[0] and len(u) > 1 and len(v) > 1 and not a.left)
        for s in (a, b):
            _, call, nested = s.stack
            require(s.words[call-1] == "structure" and owner(s, nested)[0] == "function")
            s.trailing([-1])
        return "r-paired-closures"
    require(u[-1] == v[-1] and x and y and x[0] == y[0] and (set(x) <= set(y) or set(y) <= set(x)))
    require(a.left in ("", "}", ")}", "}}") and a.right in ("{", "{{", "{("))
    shared = (set(x) & set(y)) - {"..."}
    require([k for k in x if k in shared] == [k for k in y if k in shared])
    if u != v:
        require(a.left == "}" and min(len(u), len(v)) == 1 and abs(len(u)-len(v)) == 1)
    else:
        require(a.anchors(a.missing) == b.anchors(b.missing))
    if a.right == "{{":
        require(owner(a, a.stack[1])[0] == owner(b, b.stack[1])[0] == "if")
        require(a.anchors(a.stack[1:]) == b.anchors(b.stack[1:]))
    elif a.right == "{(":
        require(a.words[a.stack[1]-1] == b.words[b.stack[1]-1] == "c")
        require(a.trailing(a.stack[1:]) == b.trailing(b.stack[1:]))
    if a.words[-1] == "{" or b.words[-1] == "{":
        require(a.stack[0] == len(a.words)-1 and b.stack[0] == len(b.words)-1
                and x == y and len(x) >= 3 and "#' @export" in a.source)
    else:
        require(a.trailing([-1]) == b.trailing([-1]))
    return "r-paired-declarations"


def conditional(s):
    w = s.words
    brace = s.stack[0]
    require(not s.left and s.right == "{" and owner(s, brace)[0] == "if" and w[:2] == ["if", "("])
    if brace == len(w)-1:
        require(w[2:5] == ["!", "is.function", "("] and w[5] in ("try", "tryCatch")
                and w[6:9] == ["(", "get", "("] and 8 in s.pairs)
        return w[7:s.pairs[8]+1]
    require(w[brace+1:brace+5] == ["cli_abort", "(", "message", "="] and s.pairs[brace+2] == len(w)-1)
    _, fields = r.arguments(w, brace+3, len(w)-1, s.pairs)
    require(list(fields) == ["message", "class", "call"] and fields["call"] == ("call",)
            and fields["message"][:5] == ("message", "%", "|", "|", "%")
            and r.text_literal(fields["message"][5:]))
    return s.leading([0, 1]), s.trailing([-1])


def moved_method(s):
    """A list close shifts across a newly inserted or removed function member."""
    w = s.words
    require(s.left in (")))})", ")})}))") and not s.right)
    k = s.missing[3]
    require(w[k] == "}" and w[k+1:k+2] in ([","], [")"]))
    if w[k+1] == ",":
        require(w[k+2:k+7] == ["finalize", "=", "function", "(", ")"]
                and k+7 in s.pairs and w[k+7] == "{" and s.pairs[k+7]+1 == s.missing[4])
        require(all(s.changed(t) for t in s.tokens[k:s.pairs[k+7]]))
    return s.leading(s.missing[:3]), s.trailing(s.missing[4:]), w[k+1]


def blocks(a, b):
    require((a.left, a.right) == (b.left, b.right))
    x, y = a.words, b.words
    if a.right.startswith("{") and a.stack[0]-1 in a.matched and b.stack[0]-1 in b.matched:
        if owner(a, a.stack[0])[0] == "function":
            return signatures(a, b)
        if a.right == "{{((":
            for s in (a, b):
                outer, inner, first, last = s.stack
                require(owner(s, outer)[0] == owner(s, inner)[0] == "if"
                        and s.words[first-1] == "showNotification" and s.words[last-1] == "paste")
            require(a.anchors([a.stack[0], *a.stack[2:]]) == b.anchors([b.stack[0], *b.stack[2:]]))
            return "r-paired-notification"
        require(conditional(a) == conditional(b))
        return "r-paired-condition"
    if a.left == ")})" and a.right == "({":
        for s in (a, b):
            op, brace = s.stack
            require(s.words[op-2:brace+1] == ["<-", "renderUI", "(", "{"] and op >= 5
                    and s.words[op-4] == "$" and r.field_name(s.words[op-3:op-2]))
        require(a.leading(a.missing) == b.leading(b.missing)
                and a.trailing([-1]) == b.trailing([-1]))
        return "r-paired-render"
    if a.left == ")}}})" and not a.right:
        for s in (a, b):
            first, close = s.missing[:2]
            require(s.words[close] == "}" and "set_selected" in s.words[close+1:s.missing[2]]
                    and s.words[s.missing[2]-6:s.missing[2]-3] in (["private", "$", "set_selected"],
                                                                  ["set_selected", "(", "input"]))
            s.leading([first])
            s.trailing(s.missing[2:])
        return "r-paired-handler"
    if a.left in (")))})", ")})}))") and not a.right:
        u, v = moved_method(a), moved_method(b)
        require(u[:2] == v[:2] and u[2] != v[2])
        return "r-paired-list-method"
    if a.left == "})}" and not a.right:
        require(x[:4] == y[:4] == ["}", ")", "}", ","] and min(len(x), len(y)) == 4)
        w = max((x, y), key=len)
        require(w[5:] == ["=", "function", "(", ")", "private", "$", "finalize", "(", ")", ","]
                and r.field_name(w[4:5]) and a.leading(a.missing) == b.leading(b.missing))
        return "r-paired-delegation"
    if a.left == "))" and not a.right:
        for s in (a, b):
            first, last = s.missing
            require(s.words[first+1:first+4] == ["{", "standardGeneric", "("]
                    and s.pairs.get(first+1) == last-1 and last == len(s.words)-1
                    and len(s.fields(0, first, formal=True)) >= 3)
        require(a.trailing(range(a.missing[0]+2, len(x))) == b.trailing(range(b.missing[0]+2, len(y))))
        return "r-paired-generic"
    if a.left == "))}" and a.right == "{":
        for s in (a, b):
            i, j, k = s.missing
            require(s.words[i+1:j] in ([], [",", '"."']) and j+1 == k
                    and s.words[k:k+3] == ["}", "else", "{"] and len(s.fields(0, i)) >= 3)
        require(a.leading(range(a.missing[0])) == b.leading(range(b.missing[0]))
                and a.trailing(a.missing[1:]) == b.trailing(b.missing[1:]))
        return "r-paired-punctuation"
    raise SyntaxError("unsupported block boundary")
