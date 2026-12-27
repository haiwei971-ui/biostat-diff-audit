"""Pair reciprocal edits to R wrappers across short, unchanged source gaps."""
from . import r_rules as r, r_structural as frames
from .r_edges import require

CHECKS = {
    "r-block-wrapper": "Check the omitted statements and return value after adding or removing method braces.",
    "r-delay-wrapper": "Check the evaluation environment and forcing point of the deferred assignment.",
    "r-method-wrapper": "Trace the extracted function through method dispatch and check argument forwarding.",
}


def edge(a, b):
    """Identify a signed extra opener and/or closer. Require both ends later."""
    for sign, x, y in ((1, a, b), (-1, b, a)):
        if x.left in (")", ")}") and y.left == ")" and x.right in ("{(", "(", ""):
            if ([t for t in x.words if t not in ("{", "}")] != y.words or
                    x.words[-1] != "," or y.words[-1] != ","):
                continue
            # Only braces around a single method body may be asymmetric.
            inbound, outbound = x.left == ")}", x.right == "{("
            require(inbound or outbound)
            require(y.right == ("(" if x.right else ""))
            for i, t in enumerate(x.words):
                if t == "{":
                    require(i and x.words[i-1] == ")" and x.changed(x.tokens[i]))
                    if i in x.pairs:
                        end = x.pairs[i]
                        require(x.pairs.get(i+2) == end-1 and x.changed(x.tokens[end]))
                if t == "}":
                    require(x.words[i+1:i+2] == [","] and x.changed(x.tokens[i]))
            if outbound:
                k, op = x.stack
                require(op == k+2 and r.field_name(x.words[k+1:op]))
            return "r-block-wrapper", sign, inbound, outbound
        if not x.left and not y.left and x.right == "((" and y.right == "(":
            op, inner = x.stack
            require(op and x.words[op-1] == "delayedAssign" and inner == op+4 and
                    r.text_literal(x.words[op+1:op+2]) and x.words[op+2] == ",")
            start = y.stack[0]-1
            require(start >= 5 and y.words[start-4:start] == ["%", "<", "~", "%"] and
                    y.words[start-5] == r.text_literal(x.words[op+1:op+2])
                    and x.words[inner-1:] == y.words[start:])
            return "r-delay-wrapper", sign, False, True
        if x.left == "))" and y.left == ")" and not x.right and not y.right:
            k, close = x.missing
            require(k+1 == close and x.changed(x.tokens[close]) and x.line(close) == ")"
                    and x.words[:close]+x.words[close+1:] == y.words)
            return "r-delay-wrapper", sign, True, False
        if not x.left and not y.left and x.right == "({{" and y.right == "{{":
            op = x.stack[0]
            require(op and x.words[op-1] == "setMethod" and
                    x.words[x.stack[-1]:] == y.words[y.stack[-1]:] and
                    all(frames.check_margin(s, s.stack[-2]) == "function" for s in (x, y)))
            return "r-method-wrapper", sign, False, True
        if x.left == "})" and y.left == "}" and not x.right and not y.right:
            require(x.missing[0]+1 == x.missing[1] and x.line(x.missing[1]) == "})"
                    and x.words[:x.missing[1]] == y.words[:y.missing[0]+1]
                    and "setMethod" in x.words)
            return "r-method-wrapper", sign, True, False
    raise SyntaxError("No reciprocal wrapper")


def candidate(h, extract):
    a = frames.side(h.old, h.old_start, h.removed)
    b = frames.side(h.new, h.new_start, h.added)
    kind, sign, left, right = edge(a,b)
    for s in (a,b):
        require(s.words[-1] not in frames.OPS and not any(
            s.changed(t) and t.text in r.CALLS - {"length"} for t in s.tokens))
    old = frames.extract_side(a, h.old_start, extract)
    new = frames.extract_side(b, h.new_start, extract)
    require(not old and not new)
    return kind, sign, left, right


def linked(rows, extract):
    """Commit a chain only after every complementary boundary has been found."""
    if len(rows) > 128:
        return
    chain = []
    pending = None
    for i, (h, part) in enumerate(rows):
        if part:
            continue
        try:
            kind, sign, left, right = candidate(h, extract)
            if left:
                require(chain and (kind, sign) == pending)
                prev = chain[-1]
                require(i-prev <= 4 and all(frames.adjacent(rows[k][0], rows[k+1][0])
                                            for k in range(prev, i)))
                if kind == "r-method-wrapper":
                    require(h.heading.startswith("setMethod("))
                else:
                    require(i == prev+1 and h.heading == rows[prev][0].heading)
            else:
                chain = []
                pending = kind, sign
            chain.append(i)
            if not right:
                for j in chain:
                    yield j, kind, tuple(k for k in chain if k != j)
                chain = []
        except (SyntaxError, IndexError, ValueError, RecursionError, OverflowError, KeyError):
            chain = []
