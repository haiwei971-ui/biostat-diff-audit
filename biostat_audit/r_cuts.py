"""Last-resort paired R fragments with explicit checks for both cut points.

The margins below supply only delimiters and inert tail operands. They never
supply a missing callee. Both revisions still go through the rule extractor.
"""
from bisect import bisect_right
import re

from . import r_edges, r_frames, r_rules as r, r_guards, r_sequences
from .r_edges import require

DANGER = (r_frames.SENSITIVE - {"length"}) | {"na.rm", "tolerance", "CNSR", "event", "status", "by.x", "by.y",
                               "relationship", "conf.level", "ties", "lower.tail", "alternative"}
BAD = r_frames.INCOMPLETE | {":::", "?", ";"}


def scan(src, edits, first, lead, tail):
    """Index anchors by shared diff line, so unequal insertion lengths are OK."""
    tokens = list(r.lex(src))
    require(0 < len(tokens) <= 2048)
    missing, stack, matched = r_edges.delimiters(tokens)
    lines = [-1] + [i for i, c in enumerate(src) if c == "\n"]
    require(len(stack) + len(missing) <= 9)
    unchanged = {n: k for k, n in enumerate(i for i in range(len(lines)) if first+i not in edits)}

    def row(t):
        return bisect_right(lines, t.start)-1

    def anchor(t):
        n = row(t)
        require(n in unchanged)
        return unchanged[n], t.start-lines[n], t.text

    start = lines[lead]+1 if lead < len(lines) else len(src)
    stop = lines[-tail]+1 if tail else len(src)
    s = r_edges.Side(src, tokens, start, stop, lambda t: row(t) not in unchanged,
                     anchor, missing, stack, matched, None)
    for k, t in enumerate(tokens):
        if "\n" in t.text:
            require(all((n in unchanged) == (row(t) in unchanged)
                        for n in range(row(t), bisect_right(lines, t.end-1))))
        if t.text in {":::", ";"}:
            require(not s.changed(t))
        if k and t.text in {")", "}", "]", ","} and s.words[k-1] in BAD:
            require(t.text == "," and s.words[k-1] == "=" and k >= 2 and
                    s.words[k-2].startswith(chr(96)))  # switch fall-through
        if t.text == "function":
            close = s.pairs.get(k+1)
            require(close and s.words[k+1] == "(" and close+1 < len(tokens))
            r_frames.formal_names(s, k+1, close)
        if t.text == "if":
            close = s.pairs.get(k+1)
            require(close and s.words[k+1] == "(" and close > k+2 and close+1 < len(tokens))
        if t.text in {"<-", "="}:
            if k+1 == len(tokens):
                require(t.text == "<-" and not s.changed(t))
            else:
                require(s.words[k+1] not in {"=", "<-", "::", "|>", "%>%", "else"})
                if "\n" in src[t.end:tokens[k+1].start] and s.changed(t):
                    # A second assignment cannot complete a dangling operand.
                    require(s.words[k+2:k+3] not in (["="], ["<-"]))
    require(s.words[-1] not in BAD - {",", "<-"})
    require(all(s.words[k] != "(" or k > 0 and s.words[k-1] not in r_frames.SENSITIVE
                for k in s.stack) or s.right == "((" and s.words[s.stack[0]-1] == "expect_equal")
    require(not r_guards.guards(s))
    return s


def edited(s):
    return [t.text for t in s.tokens if s.changed(t)]


def strip_packages(w):
    return [v for i, v in enumerate(w) if v != "::" and w[i+1:i+2] != ["::"]]


def method_names(s):
    w = s.words
    found = []
    for i in range(2, len(w)):
        if w[i-1:i+1] == ["=", "function"] and r.field_name(w[i-2:i-1]):
            found.append(w[i-2])
    require(len(set(found)) == len(found))
    return found


def class_edge(a, b):
    """R6 public/private method and parameter lists with visible delimiters."""
    shape = a.left, a.right
    x, y = method_names(a), method_names(b)
    if shape in (("})})", ""), ("}})", ""), ("}))", ""), ("))", ""), (")", "")):
        require(x or y)
        if x != y:
            small, large = sorted((x, y), key=len)
            require(len(large) == len(small)+1 and all(name in large for name in small))
            s = a if x == large else b
            extra, = set(large)-set(small)
            require(any(s.changed(t) and t.text == extra and s.words[i+1:i+3] == ["=", "function"]
                        and s.words[s.pairs[i+3]+1] == "{" for i, t in enumerate(s.tokens)))
        elif shape == ("}))", ""):
            # A group of null members adjacent to an unchanged method.
            for s in (a, b):
                w = edited(s)
                require(len(w) % 4 == 0 and all(r.field_name(w[k:k+1]) and w[k+1:k+4] ==
                        ["=", "NULL", ","] for k in range(0, len(w), 4)))
        else:
            require(a.anchors(a.missing) == b.anchors(b.missing))
            for s in (a, b):
                require(any(s.words[k] == "{" and s.tokens[k].end <= s.start
                            and s.tokens[end].start >= s.stop for k, end in s.pairs.items()))
        for s in (a, b):
            require(s.words[-1] in (")", ",") and s.line(s.missing[-1]) in (")", "),"))
        return "r-class-members"
    if shape == ("", "{"):
        require(x == y and len(x) == 1)
        for s in (a, b):
            k = s.stack[0]
            require(s.words[k-1] == ")" and s.words[s.matched[k-1]-1] == "function")
            require(s.trailing([k]) and len(s.fields(0, s.matched[k-1]-4)) >= 3)
        return "r-class-fields"
    if shape == ("", "{(["):
        require(x == y and len(x) >= 2)
        for s in (a, b):
            block, call, sub = s.stack
            require(s.words[call-1] == "as.list" and sub > call+1 and s.words[block-1] == ")"
                    and s.words[s.matched[block-1]-1] == "function" and s.tokens[block].start < s.stop)
            require(len(s.fields(sub+1, len(s.words))) >= 2 and s.tokens[sub+1].start >= s.stop)
        return "r-class-subscript"
    require(shape in (("}))", "("), (")", "("), ("})))", "(")))
    for s in (a, b):
        w, k = s.words, s.stack[0]
        require(s.trailing([k-1, k]) and r.field_name(w[k-1:k]))
        first = s.missing[-2]+2 if len(s.missing) > 1 else 0
        require(not first or w[first-1] == ",")
        stop = s.missing[-1]
        args, named = r.arguments(w, first, stop, s.pairs)
        require(not args and named and all(v for v in named.values()))
        require(any(len(v) >= 3 and (v[0].startswith("p_") or v[0] == "list")
                    and v[1] == "(" and v[-1] == ")" for v in named.values()))
        require(all(w[i-1] not in BAD for i in s.missing if i))
    return "r-parameter-schema"


def terminal(a, b):
    """Whole new declarations following a shared closing line, including local()."""
    s, t = sorted((a, b), key=lambda x: len(x.tokens))
    require(s.left in ("}", ")}", ")") and not s.right and len(s.tokens) >= 2)
    require(s.words == t.words[:len(s.words)] and s.anchors(s.missing[:-1]) == t.anchors(t.missing[:-1])
            and s.line(s.missing[-1]) == t.line(t.missing[-1]))
    require(s.words[-1] in ("}", ")") and (s.words[-1] == "}" or s.left == "}"))
    i, w = len(s.words), t.words
    require(i < len(w) and all(t.changed(x) for x in t.tokens[i:]))
    names = set()
    while i < len(w):
        tok = t.tokens[i]
        require(t.source.rfind("\n", 0, tok.start)+1 == tok.start and r.field_name(w[i:i+1])
                and w[i] not in names and w[i+1:i+2] == ["<-"])
        names.add(w[i])
        i += 2
        require(i+1 in t.pairs and w[i+1] == "(" and r.SIMPLE_NAME.fullmatch(w[i]))
        op, end = i, t.pairs[i+1]
        i = end+1
        if w[op] == "function":
            require(i < len(w))
            if w[i] == "{" and i in t.pairs:
                i = t.pairs[i]+1
            elif i+1 in t.pairs and w[i+1] == "(":
                i = t.pairs[i+1]+1
            else:
                require(w[i+1:i+2] == [":"] and i+2 < len(w)
                        and all(r.number(w[l]) is not None for l in (i, i+2)))
                i += 3
        elif w[op] == "local":
            require(w[op+2] == "{" and t.pairs.get(op+2) == end-1)
        else:
            require(len(names) > 1 and all(r.field_name([v]) or v == "," for v in w[op+2:end]))
    return "r-complete-definitions"


def test_boundary(a, b):
    shape = a.left, a.right
    if shape == ("", "(("):
        u, v = edited(a), edited(b)
        require({tuple(u), tuple(v)} == {("expect_equal", "("), ("expect_identical", "(")})
        for s in (a, b):
            op, nested = s.stack
            require(s.words[op-1] in ("expect_equal", "expect_identical") and
                    s.words[nested-1] == "seq" and s.trailing([nested-1, nested]))
            require(s.words[op+2] == "(" and s.pairs.get(op+2) == nested-3
                    and s.words[nested-2] == "," and s.words[-1] == ",")
        return "r-assertion-kind"
    if shape == (")})})", ""):
        short, long = sorted((a, b), key=lambda s: len(s.tokens))
        pos = short.missing[-2]
        w = long.words
        require(short.missing[-1] == len(short.words)-1 and short.missing[-2]+1 == short.missing[-1]
                and short.anchors(short.missing) == long.anchors(long.missing)
                and short.words[:pos] == w[:pos] and w[pos:pos+2] == ["it", "("])
        require(long.pairs.get(pos+1) == len(w)-3 and w[pos+3:pos+5] == [",", "{"]
                and long.pairs.get(pos+4) == len(w)-4 and r.text_literal(w[pos+2:pos+3])
                and all(long.changed(t) for t in long.tokens[pos:-2]))
        return "r-nested-example"
    if shape == ("})})", "({"):
        simple, custom = sorted((a, b), key=lambda s: len(s.words))
        require(edited(simple) == ["}", ")"])
        change = edited(custom)
        require(change[:7] == ["}", ",", "transform", "=", "function", "(", "x"]
                and change[7:10] == [")", "gsub", "("] and len(change) == 17
                and change[11::2] == [",", ",", ")"] and change[-3:] == ["x", ")", ")"]
                and all(r.text_literal([change[k]]) for k in (10, 12)))
        require(simple.anchors(simple.missing[2:]+simple.stack) == custom.anchors(custom.missing[2:]+custom.stack))
        return "r-snapshot-transform"
    if shape == ("", "({(("):
        for s in (a, b):
            op, brace, cls, public = s.stack
            require(s.words[op-1] == "test_that" and s.words[cls-1] == "R6Class"
                    and s.words[public-1] == "list" and s.trailing([public-1, public]))
            require(s.leading([op, brace]) and (s.words[cls-3:cls-1] == ["R6", "::"] or s.words[cls-2] == "="))
        require(strip_packages(a.words[a.stack[2]-1:]) == strip_packages(b.words[b.stack[2]-1:]))
        return "r-test-class"
    require(a.left in ("})", ")})") and a.right == "({")
    require(a.leading(a.missing) == b.leading(b.missing))
    for s in (a, b):
        op, brace = s.stack
        require(op == s.missing[-1]+2 and s.words[op-1] == "test_that" and brace == op+3
                and s.words[brace-1] == "," and r.text_literal(s.words[op+1:op+2]))
        require(s.words[brace+2:brace+3] == ["<-"] and s.trailing([len(s.words)-1]))
    if a.words[-1] == "<-" or b.words[-1] == "<-":
        require(len(a.words) == len(b.words) and a.words[-1] == b.words[-1] == "<-"
                and a.words[-2] == b.words[-2] and len(edited(a)) == len(edited(b)) == 5)
        return "r-renamed-test-rhs"
    x, y = edited(a), edited(b)
    require(x[:2] == y[:2] and x[3:7] == y[3:7] and x[8:] == y[8:] and len(x) > 9
            and x[6] == "<-" and x[8] == "(" and r.field_name(x[7:8]) and r.field_name(y[7:8])
            and (x[7] == y[7]+".default" or y[7] == x[7]+".default"))
    require(a.words[a.stack[1]+1:a.stack[1]+3] == b.words[b.stack[1]+1:b.stack[1]+3])
    return "r-renamed-test-method"


def blocks(a, b):
    w, z = edited(a), edited(b)
    shape = a.left, a.right
    if shape == ("", "{(("):
        require({tuple(w), tuple(z)} == {("rlang", "::", "warn", "("), ("cli", "::", "cli_warn", "(")})
        for s in (a, b):
            op = s.stack[-1]
            require(s.words[op-1] == "c" and s.leading(s.stack[:1]) and s.trailing([op])
                    and all(v == "," or r.text_literal([v]) for v in s.words[op+1:]))
        return "r-warning-text"
    if shape == ("}", "{("):
        short, long = sorted((a, b), key=lambda s: len(s.words))
        change = edited(long)
        require(not edited(short) and change[:4] == ["}", "else", "if", "("] and
                long.missing == [0] and long.words[len(change):] == short.words
                and long.words[long.pairs[3]+1] == "{" and long.pairs[long.pairs[3]+1] == len(change))
        require(short.trailing(short.stack) == long.trailing(long.stack))
        return "r-else-insert"
    if shape == ("", "{{"):
        short, long = sorted((w,z), key=len)
        require(short[:3] == ["if", "(", "!"] and short[-2:] == [")", "{"]
                and long[-2:] == ["else", "{"] and "return" in long and short[3:-1] ==
                long[long.index("if")+2:long.index("{")])
        require(a.trailing(a.stack[1:]) == b.trailing(b.stack[1:]))
        return "r-early-return"
    if shape == (")}}", "("):
        require({tuple(w), tuple(z)} == {("}", "else", "{", "}"), ("}",)}
                and a.leading(a.missing[:2]) == b.leading(b.missing[:2])
                and a.trailing(a.stack) == b.trailing(b.stack))
        return "r-empty-else"
    if shape == ("}}", ""):
        short, long = sorted((w, z), key=len)
        require(short[:2] == ["}", "else"] and long[:5] == ["}", "else", "{", "if", "("]
                and long[-3] == "else" and long[-1] == "}" and long[-len(short)-1:-3] == short[2:]
                and a.trailing(a.missing[1:]) == b.trailing(b.missing[1:]))
        return "r-else-branch"
    if shape == ("", "{("):
        require(a.leading(a.stack) == b.leading(b.stack) and a.words[a.stack[1]-1] == "tryCatch"
                and a.words[a.stack[1]+1] == "{" and a.words[-2:] == b.words[-2:] == ["}", ","])
        require(all(s.pairs[s.stack[1]+1] == len(s.words)-2 for s in (a, b)))
        return "r-try-body"
    if shape == ("}", "({({("):
        require(len(w) == len(z) == 3 and w[1:] == z[1:] == ["(", "{"] and
                all(r.field_name(v[:1]) and v[0].startswith("with_") for v in (w, z)))
        require(a.leading(a.missing) == b.leading(b.missing)
                and a.trailing(a.stack[2:]) == b.trailing(b.stack[2:])
                and a.words[a.stack[2]-1] == "reactive")
        return "r-reactive-wrapper"
    if shape == ("", "{({{"):
        require(w[-5:] == z[-5:] and w[-5:] == ["function", "(", ".x", ")", "{"]
                and w[:-9] == z[:-7] and w[-9:-5] == ["purrr", "::", "map_dbl", "("]
                and z[-7:-5] == ["sapply", "("] and a.words[a.stack[1]-4] in r.PIPES)
        return "r-mapped-function"
    require(shape == ("}", "{"))
    if a.missing == b.missing == [0]:
        require(a.leading(a.stack) == b.leading(b.stack) and a.words[3] == b.words[3] == "function"
                and w[-2:] == z[-2:] == ["|","|"] and len(w) != len(z)
                and (w[-len(z):] == z or z[-len(w):] == w))
        return "r-predicate-chain"
    short, long = sorted((a, b), key=lambda s: len(s.words))
    require(short.trailing(short.missing+short.stack) and long.trailing(long.stack)
            and short.words[short.missing[0]-1] == long.words[long.missing[0]-1] == ")"
            and short.words[short.missing[0]+1:] == long.words[long.stack[0]-6:])
    first = long.missing[0]+1
    stop = long.stack[0]-6
    require(0 < first < stop and long.words[stop-1] == "}")
    while first < stop:
        require(long.words[first+1:first+3] == ["<-", "function"] and
                long.words[long.pairs[first+3]+1] == "{")
        first = long.pairs[long.pairs[first+3]+1]+1
    require(first == stop)
    return "r-function-removal"


def fields(a, b):
    shape = a.left, a.right
    if shape == ("", ""):
        for s in (a, b):
            w = s.words
            names = [v for v in w if v.startswith(chr(96))]
            require(len(names) == len(set(names)) >= 5 and w[-1] == ",")
            i = 0
            while i < len(w):
                require(w[i] in names and w[i+1] == "=")
                i += 2
                if r.text_literal(w[i:i+1]):
                    i += 1
                require(w[i] == ",")
                i += 1
        return "r-switch-labels"
    if shape == ("", "(("):
        for s in (a, b):
            op, sub = s.stack
            if s.words[op-1] == "stop":
                require(s.words[sub-1] == "sprintf" and s.trailing([op, sub])
                        and s.words[op-2] == "=")
                args, named = r.arguments(s.words, 0, op-4, s.pairs)
                require(not args and len(named) >= 4 and all(r.text_literal([k]) and v
                                                             for k,v in named.items()))
            else:
                require(s.words[op-2:op] == ["$", "div"] and s.words[sub-1] == "css"
                        and s.words[-1] == "," and s.anchors(s.stack))
                require(all(v in ("if", "isTRUE", "(", ")", ",", "$") or r.field_name([v])
                            for v in edited(s)))
        require(a.anchors(a.stack) == b.anchors(b.stack))
        return "r-nested-fields"
    if shape == (")}", ""):
        require(a.trailing(a.missing[-1:]) == b.trailing(b.missing[-1:]))
        for s in (a,b):
            k = s.missing[0]
            require(k >= 5 and s.words[k-1] not in BAD and s.words[-1] == "}")
            fixed = s.fields(0, k)
            require(len(fixed) >= 3 and s.words[k+1] != ",")
            if s.words[1] == "(":
                require("PACKAGE" in s.words[:k] and "list" in s.words[k:] and
                        s.words[0] in ("as.double", "as.integer"))
            else:
                require(s.words[k+2] in r.PIPES and all(r.field_name([v]) for v in s.words[:5:2]))
        return "r-argument-tail"
    if shape == ("", "(") and a.words[a.stack[0]-1] == b.words[b.stack[0]-1] == "tribble":
        for s in (a, b):
            op = s.stack[0]
            require(s.words[op+1] == "~" and s.words[op-2] in ("<-", "::"))
            i = 0
            while i < op and s.words[i] == "library":
                require(s.words[i:i+2] == ["library", "("] and r.field_name(s.words[i+2:i+3]))
                i = s.pairs[i+1]+1
            require(strip_packages(s.words[i:op]) == [s.words[i], "<-", "tribble"])
        require(a.words[a.stack[0]:] == b.words[b.stack[0]:])
        return "r-table-preamble"
    require(shape in (("", "("), (")", "(")) and strip_packages(a.words) == strip_packages(b.words)
            and a.words != b.words and a.anchors(a.missing+a.stack) == b.anchors(b.missing+b.stack))
    if a.left:
        require(a.words[a.stack[0]-1].startswith("expect_") and a.leading(a.stack+a.missing))
    else:
        require(a.trailing(a.stack) == b.trailing(b.stack))
    return "r-qualified-field"


def literal_pair(old, new):
    """Accept a string cut only on the unchanged edge, or an identical entire literal."""
    if all(x.split("\n")[-2].strip().endswith('glue::glue("') for x in (old, new)):
        a, b = old.split("\n"), new.split("\n")
        require(a[-2:] == b[-2:] and a[-1].strip().startswith("(function() {{")
                and a[:3] == b[:3] and len(a) == len(b) == 7)
        x, y = ([t.text for t in r.lex(v[3])] for v in (a,b))
        require(x.count("$") >= 2 and any(y == x[:k]+["(", ")"]+x[k:] and x[k-2] == "$"
                                         for k in range(2, len(x))))
        return "r-script-edge", "", '"\n)}}'
    a, b = list(r.lex(old)), list(r.lex(new))
    require(a and b and r.text_literal([a[0].text]) and a[0].text == b[0].text and "\n" in a[0].text)
    x, y = ([t.text for t in ts] for ts in (a, b))
    require(x[1:6] == [",", "call", "=", "caller_env", "("] and y[1:3] == [")", "}"])
    for tokens in (a,b):
        missing, stack, _ = r_edges.delimiters(tokens)
        require([tokens[k].text for k in missing] == [")","}"] and
                [tokens[k].text for k in stack] == ["{"])
    require(x[6:8] == ["0", ")"] and x[-9:] == [",", "call", "=", "caller_env", "(", "1", ")", ")", "}"]
            and y[-6:] == [",", "call", "=", "call", ")", "}"])
    k = y.index("function")
    end = y.index(")", k)
    require(y[end-5:end+1] == [",", "call", "=", "caller_env", "(", ")"])
    require(x[8:-9] == y[1:end-5]+y[end+1:-6])
    return "r-diagnostic-call", "{(", "\n}"


def margins(h, lead, tail):
    require(len(h.old)+len(h.new) <= 48000 and (lead >= 3 or h.old_start == h.new_start == 1))
    if tail >= 3 and h.old_start > 1:
        try:
            return literal_pair(h.old, h.new)
        except (SyntaxError, ValueError):
            pass
    a = scan(h.old, h.removed, h.old_start, lead, tail)
    b = scan(h.new, h.added, h.new_start, lead, tail)
    require((a.left, a.right) == (b.left, b.right))
    sensitive = set(edited(a)+edited(b)) & DANGER
    # An entire inserted it() example is enclosed by shared braces. Its
    # inner calls are complete and the normal extractor can inspect them.
    if sensitive and a.left != ")})})":
        require(sensitive == {"expect_equal"} and a.right == "((" and not a.left)
    require(not a.left or min(h.old_start, h.new_start) > 1)
    if not tail:
        method = terminal(a,b)
    elif not lead and a.right == "{" and not a.left:
        x,y = edited(a), edited(b)
        require(x == y and x[:2] == ["data", "("] and x[-1] == ")" and x.count("(") == 1
                and a.words[-1] == b.words[-1] == "<-" and a.trailing([len(a.words)-1])
                and a.anchors(a.stack) == b.anchors(b.stack) and "set.seed" in a.words)
        method = "r-data-setup"
    elif a.right == "({" or a.right == "({((" or a.left == ")})})" or (
            a.right == "((" and "expect_equal" in edited(a)+edited(b)):
        require(tail >= 3 or a.left == ")})})" and tail == 1)
        method = test_boundary(a,b)
    else:
        require(tail >= 3 and a.words[-1] != "<-" and b.words[-1] != "<-")
        require(not sensitive)
        if re.match(r"^\s*[\w.]+\s*(?:<-|=)\s*(?:R6::)?R6Class\s*\(", h.heading):
            method = class_edge(a,b)
        elif "{" in a.right or a.left in (")}}", "}}"):
            method = blocks(a,b)
        else:
            method = fields(a,b)
    head = "".join(r.PAIRS[v] for v in reversed(a.left))
    end = "".join(r.CLOSERS[v] for v in reversed(a.right))
    if method in ("r-qualified-field", "r-nested-fields", "r-switch-labels", "r-class-fields") and not a.left:
        head, end = "(" + head, end + ")"
    elif a.words[-1] == "," and not a.right:
        require(b.words[-1] == ",")
        head, end = "(" + head, end + ")"
    pad = " .__unseen_rhs__" if a.words[-1] == "<-" else ""
    return method, head, pad+"\n"+end


# Visible edits where the enclosing call, assertion or caller remains unknown.
TASKS = {
    "r-nested-fields": "Check which enclosing call receives these fields and how it evaluates nested arguments.",
    "r-argument-tail": "Confirm the omitted callee, positional arguments and downstream uses of returned elements.",
    "r-parameter-schema": "Check the parameter definitions, defaults, validation and forwarding to the model.",
    "r-assertion-kind": "Compare the assertion kinds and effective tolerance, including arguments below this hunk.",
    "r-snapshot-transform": "Inspect the snapshot transform and confirm it does not conceal meaningful differences.",
    "r-diagnostic-call": "Verify the reported caller after the diagnostic argument was moved.",
    "r-qualified-field": "Verify the package binding and receiving argument against the enclosing call.",
    "r-mapped-function": "Check the mapped function's return type and simplification for empty and missing inputs.",
    "r-test-vector": "Inspect the omitted vector entries and compare both branches of the conditional assertion.",
    "r-class-fields": "Check the added class defaults and the public or private member list in both revisions.",
}


def recover(h, lead, tail, extract):
    try:
        method, prefix, suffix = margins(h, lead, tail)
        left = extract(prefix+h.old+suffix, h.old_start)
        right = extract(prefix+h.new+suffix, h.new_start)
    except (KeyError, IndexError) as exc:
        raise SyntaxError("missing R fragment anchor") from exc
    return left, right, method, None


def vector_pair(first, last, extract):
    """A literal vector is moved out of a direct assertion into two branches.

    Require matching omitted ranges, unambiguous bindings and a preserved
    assertion in the same example. The omitted values stay unknown.
    """
    require(first.heading == last.heading and first.heading and first.old_start > 1)
    gap = last.old_start - first.old_start - first.old.count("\n") - 1
    require(0 < gap <= 64 and gap == last.new_start - first.new_start - first.new.count("\n") - 1)
    require(sum(len(h.old)+len(h.new) for h in (first, last)) <= 48000)
    a, b, c, d = [scan(src, edits, start, 3, 3) for h in (first, last)
                  for src, edits, start in ((h.old, h.removed, h.old_start), (h.new, h.added, h.new_start))]
    require([s.left for s in (a,b,c,d)] == ["", "", "))})", ")}})"] and
            [s.right for s in (a,b,c,d)] == ["((", "{(", "({", "({"])
    x, y, z, t = map(edited, (a,b,c,d))
    assertion = ["testthat", "::", "expect_identical", "("]
    require(x[:4] == assertion and len(x) == 8 and r.field_name(x[4:5]) and x[5:] == [",", "c", "("])
    require(y[:2] == ["if", "("] and y[-5] == "{" and r.field_name(y[-4:-3]) and
            y[-3:] == ["<-", "c", "("] and y[-4] != x[4] and z == [")"])
    require(t[:7] == ["}", "else", "{", *y[-4:]] and
            t[-10:] == [")", "}", *assertion, x[4], ",", y[-4], ")"])
    require(a.words[a.stack[-1]+1:] == b.words[b.stack[-1]+1:] and a.words[-1] == ",")
    require(all(r.text_literal([v]) is not None or v == "," for v in a.words[a.stack[-1]+1:]))
    require(c.words[:c.missing[0]+1] == d.words[:d.missing[0]+1] and
            all(r.text_literal([v]) is not None or v in ("sprintf", "(", ")", ",")
                for v in c.words[:c.missing[0]]) and
            c.trailing(c.stack) == d.trailing(d.stack) and c.words[c.stack[0]-1] == "it")
    require(not set(x+y+z+t) & DANGER and all(r.text_literal([v]) is not None or
            v in ("sprintf", "(", ")", ",") for v in t[7:-10]))
    return [(extract(first.old+"\n))", first.old_start), extract(first.new+"\n)}", first.new_start)),
            (extract("({(("+last.old+"\n})", last.old_start),
             extract("({{("+last.new+"\n})", last.new_start))]
