"""Additional paired R boundaries with visible, stable syntactic roles.

All accepted fragments go back through the normal extractors. These checks
only supply grouping for the margins, never a hidden R function name.
"""
from . import r_paired_blocks, r_rules as r
from .r_edges import require
from .r_sequences import check_ends


def stable(a, b):
    """Require the same unchanged token positions, including internal lines."""
    return (a.anchors(a.missing+a.stack) == b.anchors(b.missing+b.stack)
            and all(a.words[i-1] == b.words[j-1]
                    for i, j in zip(a.stack, b.stack) if i and j and a.words[i] == "("))


def visible_formals(s):
    """A visible function declaration up to a shared trailing comma or list."""
    w = s.words
    require(not s.left and s.right in ("(", "((") and s.stack[0] == 3
            and w[1:4] == ["<-", "function", "("] and r.field_name(w[:1]))
    end = len(w)-1
    if len(s.stack) == 2:
        require(s.stack[1] == end and w[end-1] == "list")
        # Stop before the last partially visible field.
        k = 4
        stop, end = end, 0
        while k < stop:
            if w[k] == ",":
                end = k
            k = s.pairs.get(k, k)+1
    require(end > 4 and w[end] == "," and len(s.fields(4, end, formal=True)) >= 2)
    return s.leading(range(4)), s.trailing([-1])


def field_default(s):
    """A bare list interior must have stable names and one literal deprecation."""
    w = s.words
    require(not (s.left or s.right) and w[-1] == "," and len(s.fields(0, len(w)-1)) >= 4)
    _, fields = r.arguments(w, 0, len(w)-1, s.pairs)
    require(all(r.field_name([k]) for k in fields))
    return fields


def namespace_edit(s):
    """Recognize one qualified call change, preserving the package and arguments."""
    w = s.words
    require(s.right in ("(", "((") and s.left in ("", ")"))
    op = s.stack[-1]
    require(op >= 3 and w[op-2] == "::" and r.field_name(w[op-3:op-2])
            and r.field_name(w[op-1:op]) and s.changed(s.tokens[op]))
    require(w[op-1] not in r.CALLS and len(s.fields(op+1, len(w)-(w[-1] == ","))) >= 2)
    return s.leading(s.missing+s.stack[:-1]), w[:op-1], s.trailing(range(op+1, len(w)))


def paired_calls(a, b):
    x, y = a.words, b.words
    op, other = a.stack[-1], b.stack[-1]
    if {x[op-1], y[other-1]} == {"ifelse", "if_else"}:
        require(a.right == "(" and not a.left and op == other and x[:op-1] == y[:op-1]
                and x[op-5:op-1] == ["%", "|", "|", "%"] and x[op:] == y[op:])
        for s in (a, b):
            require(len(s.fields(op+1, len(s.words))) == 3)
            s.trailing(range(op+1, len(s.words)))
        return "r-paired-conditional"
    if a.left == ")}}" and a.right == "((":
        for s in (a, b):
            first = s.stack[0]
            require(s.words[3:first] in (["tagList"], ["tags", "$", "div"])
                    and s.words[s.stack[1]-3:s.stack[1]] == ["tags", "$", "div"])
        require(a.leading(a.missing) == b.leading(b.missing)
                and a.trailing(range(a.stack[0]+1, len(x))) == b.trailing(range(b.stack[0]+1, len(y))))
        return "r-paired-widget"
    require(namespace_edit(a) == namespace_edit(b))
    return "r-paired-namespace"


def visible_call(s):
    """The visible call encloses the edits, with stable fields at its far edge."""
    w = s.words
    op = s.stack[0]
    require(op > 0 and s.right == "(" and not s.left and not s.changed(s.tokens[op])
            and w[op-1] not in r.CALLS and r.field_name(w[op-1:op]))
    if w[op-1] == "list" and w[1:3] == ["<-", "list"] and op == 3:
        _, named = r.arguments(w, op+1, len(w), s.pairs)
        require(len(named) >= 4 and all(r.text_literal([key]) and value for key, value in named.items()))
        return s.leading(range(4)), s.trailing([-1])
    if w[op-1] == "try" and w[-3:] == ["silent", "=", "TRUE"]:
        require(w[op-2] == "<-" and len(s.fields(op+1, len(w))) >= 1)
        return w[op-3:op], s.trailing([-3, -2, -1])
    require(len(s.fields(op+1, len(w)-(w[-1] == ","))) >= 2)
    if w[op-1] == "write_xpt_":
        require(w[op+2:op+4] == [",", "normalizePath"])
        return s.anchors([op-1, op]), s.trailing([-1])
    require(op == 3 and w[op-2] in ("::", "<-") and r.field_name(w[op-3:op-2]))
    return s.anchors(range(op-3, op+1)), s.trailing([-1])


def widget(s):
    """Nested tag constructors whose unclosed delimiters all have visible owners."""
    w = s.words
    signature = []
    for i in s.stack:
        if w[i] == "{":
            require(w[i-1] == "else")
            signature.append("else")
        else:
            require(i and (w[i-1] == "tagList" or w[i-3:i] in (
                ["tags", "$", "div"], ["bslib", "::", "accordion"], ["bslib", "::", "accordion_panel"])))
            signature.append(w[i-1])
    require(s.left in ("", "}}", "})))") and len(signature) >= 2)
    return signature, s.trailing([-1])


def pipe(s):
    w = s.words
    require(not s.left and s.right in ("", "(") and w[-1] in r.PIPES and w[-2] == ")")
    op = s.matched.get(len(w)-2)
    require(op and op >= 2 and (w[op-2] in r.PIPES or (op >= 4 and w[op-2] == "::" and w[op-4] in r.PIPES))
            and r.field_name(w[op-1:op])
            and w[op-1] not in r.CALLS and s.changed(s.tokens[op]) and not s.changed(s.tokens[-1]))
    return w[:op-1], s.trailing(range(op+1, len(w)))


def unchanged_edges(a, b):
    x, y = a.words, b.words
    require(stable(a, b))
    if x[-1] in r.PIPES or y[-1] in r.PIPES:
        require(pipe(a) == pipe(b))
        return "r-paired-pipe"
    if a.right == "(" and not a.left:
        require(visible_call(a) == visible_call(b))
        return "r-paired-call"
    if a.right.startswith("(("):
        require(widget(a) == widget(b))
        return "r-paired-widget"
    if a.right == "{((((" and not a.left:
        require([x[k-1] for k in a.stack] == [")", "cli_abort", "c", "setNames", "paste0"]
                and x[0] == y[0] == "if" and x != y
                and [w for w in x if w not in r.PIPES] == [w for w in y if w not in r.PIPES]
                and [j for j, w in enumerate(x) if w in r.PIPES] ==
                    [j for j, w in enumerate(y) if w in r.PIPES])
        return "r-paired-pipe-spelling"
    if a.left == ")" and a.right in ("{(", "{{(", "{{(("):
        for s in (a, b):
            require(s.missing[0]+1 == s.stack[0] and s.words[s.stack[-1]-1] not in r.CALLS)
            s.leading(s.missing + s.stack[:1])
            s.trailing([s.stack[-1], -1])
            s.fields(0, s.missing[0], formal=True)
        return "r-paired-body"
    if a.left == ")}" and a.right == "{" and x[-2:] == y[-2:] == ["else", "{"]:
        require(x[:2] == y[:2] == ["eventExpr", "="] and "handlerExpr" in x and "handlerExpr" in y)
        return "r-paired-handler"
    if a.left in (")", ")}") and a.right == "(":
        for s in (a, b):
            s.leading(s.missing)
            op = s.stack[0]
            require(s.words[op-1] == "mutate" and any(w in r.PIPES for w in s.words[:op]))
            s.trailing([op-1, op, -1])
        return "r-paired-verb"
    if a.left == "))" and not a.right and x[-1] == y[-1] == ",":
        for s in (a, b):
            start, end = s.missing
            require(s.words[start+1] in r.PIPES and s.words[end-3:end] == ["sep", "=", '""']
                    and s.words[start+2:end].count("str_replace_all") >= 1)
            s.leading([start])
            s.trailing([end])
        return "r-paired-string-pipe"
    if a.left == ")))" and not a.right:
        for s in (a, b):
            first, stop, end = s.missing
            require(stop+1 == end == len(s.words)-1 and s.words[first+1] == ",")
            s.leading([first])
            s.trailing([stop, end])
            s.fields(first+2, stop)
            require(s.words[first+2] == "element" and s.words[stop-3] == "arg_name"
                    and "message_text" in s.words[first+2:stop])
        return "r-paired-message"
    raise SyntaxError("unknown paired margin")


def calls(a, b):
    require((a.left, a.right) == (b.left, b.right))
    x, y = a.words, b.words
    if x == y and len(x) >= 3:
        require((a.left, a.right) in (("", "("), ("}", "("), (")", "((("), ("}}", "{"))
                and a.missing == b.missing and a.stack == b.stack)
        if not a.left:
            require(x[1:4] == ["<-", "function", "("] or x == ["public", "=", "list", "("])
        return "r-paired-reflow"
    if not a.left and not a.right and x[-1] == y[-1] == ",":
        u, v = field_default(a), field_default(b)
        require(list(u) == list(v))
        changed = [k for k in u if u[k] != v[k]]
        require(len(changed) == 1 and {u[changed[0]], v[changed[0]]} in (
            {("TRUE",), ("deprecated", "(", ")")}, {("FALSE",), ("deprecated", "(", ")")}))
        return "r-paired-default"
    if not a.left and a.right in ("(", "((") and x[1:4] == ["<-", "function", "("]:
        require(visible_formals(a) == visible_formals(b))
        return "r-paired-signature"
    if a.stack and a.right.endswith("(") and (a.left == ")}}" or a.changed(a.tokens[a.stack[-1]])):
        return paired_calls(a, b)
    return unchanged_edges(a, b)


def recognize(a, b):
    for s in (a, b):
        w = s.words
        if s.open_pipe is not None:
            require(s.right in ("{((((", "(") and s.open_pipe+1 < len(w))
        # Shiny UI builders accept a trailing empty argument in tag lists.
        if w[:4] == ["shiny", "::", "modalDialog", "("]:
            check_ends([t for k, t in enumerate(w) if t != "," or w[k+1:k+2] != [")"]])
        else:
            check_ends(w)
    try:
        return calls(a, b)
    except SyntaxError:
        try:
            return r_paired_blocks.blocks(a, b)
        except SyntaxError:
            return test_context(a, b)


def driver(s):
    """An edited driver setup followed by an unchanged test assertion."""
    w = s.words
    require(s.left in ("", "))}") and s.right in ("{(", "({("))
    brace, last = s.stack[-2:]
    require(brace >= 2 and r.text_literal(w[brace-2:brace-1]) and w[brace-1] == ","
            and w[last-1] == "expect_identical" and w[-1] == ",")
    if s.left:
        require(s.right == "({(" and w[brace-4:brace-2] == ["test_that", "("])
    else:
        require(brace == 2 and w[3:5] == ["skip_if_too_deep", "("])
    require(any(w[k:k+2] == ["<-", "shinytest2"] or w[k:k+2] == ["<-", "app_driver_db"]
                for k in range(brace, last)))
    return s.anchors(s.missing+s.stack), s.anchors([brace-2]), s.trailing(range(last-1, len(w)))


def test_context(a, b):
    """Limit changes in cropped tests to statements with stable neighbors."""
    require((a.left, a.right) == (b.left, b.right))
    x, y = a.words, b.words
    if a.right in ("{(", "({("):
        require(driver(a) == driver(b))
        return "r-paired-driver"
    if a.left == ")})" and a.right == "(":
        require(stable(a, b))
        for s in (a, b):
            op = s.stack[0]
            require(s.words[op-1:op+2] == ["expect_error", "(", "{"] and s.words[-2:] == ["}", ","]
                    and s.pairs.get(op+1) == len(s.words)-2 and s.line(s.missing[1]) == "})")
        return "r-paired-expectation"
    require(not a.right)
    if a.left == "))})":
        require(stable(a, b) and len(x) == len(y))
        edits = [(u, v) for u, v in zip(x, y) if u != v]
        require(len(edits) == 1 and set(edits[0]) == {"pass", "succeed"}
                and x[4:6] == ["testthat", "::"] and x[7:10] == ["(", ")", "}"]
                and x[10:14] == [",", "error", "=", "function"])
        return "r-paired-test-result"
    if a.left == ")})})":
        require(stable(a, b))
        for s in (a, b):
            s.leading(s.missing[:3])
            s.trailing(s.missing[3:])
            k = s.missing[2]+1
            for name in ("expect_equal", "expect_true", "expect_equal"):
                require(s.words[k:k+2] == [name, "("] and k+1 in s.pairs)
                k = s.pairs[k+1]+1
            require(k == s.missing[3])
        return "r-paired-expectations"
    if a.left in (")", "))"):
        for s in (a, b):
            end = s.missing[-1]
            require(s.words[end+1:end+3] == ["set.seed", "("] and s.pairs.get(end+2) == len(s.words)-1)
        require(a.trailing(a.missing[-1:]) == b.trailing(b.missing[-1:]))
        short, long = sorted((a, b), key=lambda s: len(s.words))
        k = short.missing[-1]
        require(short.words[k-1] == ")" and long.words[:k] == short.words[:k]
                and long.words[k:k+3] == [",", "variant", "="] and r.text_literal(long.words[k+3:k+4])
                and long.words[k+4:] == short.words[k:])
        return "r-paired-variant"
    raise SyntaxError("unknown test context")
