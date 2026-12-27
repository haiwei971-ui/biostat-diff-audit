"""Validate paired R margins by their owners and shared token positions.

A brace with a visible owner can contain complete changed expressions. A
parenthesis with an unknown owner cannot silently establish an unchanged call.
Only neutral delimiters are supplied to the normal extractor.
"""
from . import r_edges, r_extensions, r_rules as r
from .r_edges import require
from .r_sequences import check_ends
from .r_test_runs import test_header

TESTS = {"test_that", "describe", "it", "tar_test"}
SENSITIVE = r.CALLS | {"Surv", "coxph", "survfit", "survreg"}
INCOMPLETE = r.CONTINUE | r.PIPES | {"::", ":::", "~", "^", ":"}


def location(s, k):
    return s.anchor(s.tokens[k])


def trailing_fields(s, start):
    end = len(s.words) - (s.words[-1] == ",")
    require(end > start)
    fixed = s.fields(start, end)
    require(len(fixed) >= 2 or fixed and s.words[start-2:start] == ["list", "("]
            and "function" in s.words[start:])
    return fixed


def owner(s, k):
    """Identify a visible block from its preceding parameter list or keyword."""
    w = s.words
    require(k)
    if w[k-1] in ("else", "repeat"):
        return w[k-1]
    if w[k-1] == ",":
        if any(w[i-1:i+1] == ["observe", "("] for i in s.stack if 0 < i < k):
            return "observe"
        op = k-3
        require(op > 0 and w[op-1] in TESTS and w[op] == "(" and r.text_literal(w[op+1:op+2]))
        return tuple(w[op-1:k])
    if w[k-1] == "(":
        require(k >= 2 and w[k-2] in ("tryCatch", "expect_error", "expect_snapshot", "observe", "reactive",
                                      "with_tempdir", "tar_script"))
        return w[k-2]
    op = s.matched.get(k-1)
    if op is None:
        # The end of a parameter list is visible immediately before the body.
        require(s.missing == [k-1] and w[k-1] == ")" and s.leading([k-1]))
        s.fields(0, k-1, formal=True)
        return "parameters"
    require(op and w[op-1] in ("function", "if", "for", "while", "\\"))
    if w[op-1] == "\\":
        return "function"
    if w[op-1] == "function" and op+1 < k-1:
        s.fields(op+1, k-1, formal=True)
    return w[op-1]


def clipped_call(s, k):
    """Do not extract from the partial body of an edited sensitive call."""
    w = s.words
    require(k > 0 and w[k-1] not in SENSITIVE)
    name = w[k-1]
    if name == "c":
        require(k == 1 or w[k-2] != ",")
    if name in TESTS:
        require(w[k+2:k+4] == [",", "{"] and r.text_literal(w[k+1:k+2]))
        first = k-3 if k >= 3 and w[k-2] == "::" else k-1
        require(first == k-1 or w[first] == ("targets" if name == "tar_test" else "testthat"))
        return s.anchors(range(first, k+4))
    require(r.field_name([name]) or name in ("if", "function"))
    following = next((v for v in s.stack if v > k), len(w))
    if following < len(w) and w[following] == "{":
        owner(s, following)
    elif following == len(w):
        require(name != "function")
        return location(s, k-1), trailing_fields(s, k+1)
    else:
        require(name in ("list", "c", "observeEvent", "set_names", "discard", "tryCatch")
                or all(not s.changed(t) for t in s.tokens[k:following]))
    return location(s, k-1)


def formal_names(s, op, end):
    if op+1 == end:
        return []
    s.fields(op+1, end, formal=True)
    fields = []
    i = op+1
    while i < end:
        fields.append(s.words[i])
        while i < end and s.words[i] != ",":
            i = s.pairs.get(i, i)+1
        i += 1
    return fields


def changed_group(a, b, i, j):
    """Match a changed header only with an intact shared body or argument tail."""
    require(a.changed(a.tokens[i]) and b.changed(b.tokens[j]))
    require(a.stop < len(a.source) and b.stop < len(b.source))
    x, y = a.words, b.words
    if x[i] == "{":
        left, right = owner(a, i), owner(b, j)
        require(left == right and left in ("if", "function"))
        first, second = a.matched[i-1], b.matched[j-1]
        if left == "function":
            u, v = formal_names(a, first, i-1), formal_names(b, second, j-1)
            common = set(u).intersection(v)
            require((not u and not v or common) and
                    [k for k in u if k in common] == [k for k in v if k in common])
            if x[first-3:first-1] != y[second-3:second-1]:
                require(u == v and x[first-2] == y[second-2] == "<-")
        else:
            require(i-first > 2 and j-second > 2)
        for side, k in ((a, i), (b, j)):
            require(any(not side.changed(t) for t in side.tokens[k+1:])
                    or all(t.start < side.stop for t in side.tokens) and left == "if")
        return
    require(x[i] == "(" and i and j and x[i-1] not in SENSITIVE and y[j-1] not in SENSITIVE)
    if x[i-1] == y[j-1] == "function":
        require(i == j == 3 and x[1] == y[1] == "<-" and r.field_name(x[:1]) and r.field_name(y[:1]))
        require(x[i:] == y[j:])
        for side in (a, b):
            require(len(side.fields(4, len(side.words)-(side.words[-1] == ","), formal=True)) >= 2)
        return
    for side, k in ((a, i), (b, j)):
        require(r.field_name(side.words[k-1:k]))
    require(a.trailing(range(i+1, len(x))) == b.trailing(range(j+1, len(y))))
    if x[i-1] == y[j-1] and abs(i-j) == 2:
        short, long = (x, y) if i < j else (y, x)
        k = min(i, j)-1
        if (r.field_name(long[k:k+1]) and long[k+1] == "::" and short == long[:k]+long[k+2:]
                and len(short)-k > 4):
            return
    require(len(x) >= i+4 and len(y) >= j+4)
    # The complete assignment target is unchanged. The outer callee can be
    # renamed or acquire a namespace, but no hidden audited arguments are read.
    targets = []
    for side, op in ((a, i), (b, j)):
        w = side.words
        name = op-3 if op >= 3 and w[op-2] == "::" else op-1
        require(name >= 2 and w[name-1] == "<-" and r.field_name(w[name-2:name-1]))
        targets.append(w[name-2])
    require(targets[0] == targets[1])


def signature(s, edited):
    w = s.words
    require(s.open_pipe is None)
    check_ends(w)
    left = s.anchors(s.missing)
    for k in s.missing:
        if s.tokens[k].start < s.start or w[k] == "}":
            continue
        # Match the end of a callback body, not an unknown argument list.
        require(w[k] == ")" and k and w[k-1] == "}" and k-1 in s.missing)
    right = []
    for k in s.stack:
        if k in edited:
            continue
        t = s.tokens[k]
        if t.start >= s.stop:
            right.append(location(s, k))
        elif w[k] == "{" and k == 0:
            require(s.stack == [0] and any(name.startswith("expect_") for name in w))
            right.append(location(s, k))
        elif w[k] == "{":
            right.append((location(s, k), owner(s, k)))
        else:
            require(w[k] == "(")
            right.append((location(s, k), clipped_call(s, k)))
    return left, right


def member_list(s):
    """Whole named fields with no visible outer call, including R6 methods."""
    w = s.words
    require(not s.left and not s.right and w[-1] == ",")
    # A positional parameter can precede optional or forwarded fields.
    end = len(w)-1
    if any(r.text_literal([t]) and w[i+1] == "=" for i, t in enumerate(w[:-1])):
        args, named = r.arguments(w, 0, end, s.pairs)
        require(not args and len(named) >= 3 and all(r.text_literal([k]) and v for k, v in named.items()))
        return named
    s.fields(0, end)
    args, named = r.arguments(w, 0, len(w)-1, s.pairs)
    if args:
        require(len(args)+len(named) >= 4 and all(r.field_name(arg) for arg in args))
        require(len(set(args)) == len(args) and all(arg[0] not in named for arg in args))
        named.update((arg[0], ()) for arg in args)
    require(named and all(r.field_name([key]) for key in named))
    require(not set(named).intersection({"tolerance", "na.rm", "seed", "by", "method", "subset"}))
    return named


def complete_suite(s):
    """Complete test blocks preceding a shared clipped test at the file start."""
    require(not s.left and s.right.startswith("({"))
    op = s.stack[0]
    def header(k):
        w = s.words
        require(k > 0 and w[k-1] in TESTS and w[k:k+1] == ["("]
                and w[k+2:k+4] == [",", "{"] and r.text_literal(w[k+1:k+2]))
        if k >= 3 and w[k-2] == "::":
            require(w[k-3] == ("targets" if w[k-1] == "tar_test" else "testthat"))
            return k-3
        require(w[k-1] != "tar_test")
        return k-1
    first = header(op)
    k = 0
    if s.words[:2] == ["skip", "("] and s.pairs.get(1) == 3:
        require(r.text_literal(s.words[2:3]) and first == 4)
        k = 4
    if s.words[:4] == ["library", "(", "testthat", ")"]:
        k = 4
        for name in ("context", "data"):
            if s.words[k:k+2] == [name, "("] and k+1 in s.pairs:
                k = s.pairs[k+1]+1
    while k < first:
        p = k + (3 if s.words[k+1:k+2] == ["::"] else 1)
        require(p in s.pairs and header(p) == k and s.pairs.get(p+3) == s.pairs[p]-1)
        k = s.pairs[p]+1
    require(k == first)
    return s.anchors(range(first, len(s.words))), first


def recognize(a, b, at_top):
    require(a.left == b.left and a.right == b.right and max(len(a.tokens), len(b.tokens)) <= 4096)
    for s in (a, b):
        check_ends(s.words)
    if any(s.open_pipe is not None for s in (a, b)):
        # A cropped pipeline is only a spelling migration when both complete
        # token streams agree after replacing the two pipe spellings.
        require(all(s.open_pipe is not None for s in (a, b)))
        require(a.words != b.words and all(x == y or {x, y} == r.PIPES
                                           for x, y in zip(a.words, b.words, strict=True)))
        require(a.anchors(a.stack+a.missing) == b.anchors(b.stack+b.missing))
        require(all(k and a.words[k-1] not in SENSITIVE for k in a.stack if a.words[k] == "("))
        return "r-pipe-reflow"
    for s in (a, b):
        require(not any(t.text in {":::", ";"} and s.changed(t) for t in s.tokens))
        for prev, token in zip(s.words, s.words[1:]):
            if token == ",":
                require(prev not in INCOMPLETE - {","})
    if a.words == b.words:
        require(a.missing == b.missing and a.stack == b.stack and len(a.words) >= 2)
        return "r-token-reflow"
    if (a.left.startswith(")") and a.words[-1] != "," and b.words[-1] != ","
            and all(not s.stack or s.tokens[s.stack[0]].start >= s.stop for s in (a, b))):
        require(a.trailing(a.stack) == b.trailing(b.stack))
        # The call closes after the edit, but a function-valued member that
        # starts before the edit supplies an independent body boundary.
        if all(s.tokens[s.missing[0]].start >= s.stop for s in (a, b)):
            if all(any(s.words[k] == "{" and s.tokens[k].start < s.start
                       and s.tokens[v].start >= s.stop and s.words[k-1] == ")"
                       for k, v in s.pairs.items()) for s in (a, b)):
                require(a.anchors(a.missing) == b.anchors(b.missing))
                return "r-member-body"
            if a.left.rstrip("}") == ")":
                for s in (a, b):
                    stop = s.missing[0]
                    require(s.words[stop-1] not in INCOMPLETE)
                    s.fields(0, stop)
                    args, fields = r.arguments(s.words, 0, stop, s.pairs)
                    require(fields and len(fields)+len(args) >= 2)
                require(a.anchors(a.missing) == b.anchors(b.missing))
                return "r-clipped-fields"
    if at_top and not a.start and a.right.startswith("({") and all(
            not s.changed(s.tokens[s.stack[0]]) for s in (a, b)):
        left, n = complete_suite(a)
        right, m = complete_suite(b)
        require(left == right and n != m)
        return "r-suite-prefix"
    if a.right.startswith("({") and a.left in ("", "})"):
        if a.words[a.stack[0]-1] == b.words[b.stack[0]-1] == "test_that":
            if all(s.changed(s.tokens[s.stack[0]]) and s.tokens[s.stack[1]].end <= s.stop for s in (a, b)):
                for s in (a, b):
                    test_header(s, s.stack[0])
                    # A renamed case needs unchanged setup or assertion anchors.
                    require(len(s.words) > s.stack[1]+3 and not any(
                        t.text in r.ENVIRONMENT | {"skip", "skip_if", "skip_if_not", "set.seed"}
                        and s.changed(t) for t in s.tokens))
                    require(not s.stack[2:] and s.stack[0] > 0)
                    require(s.trailing([s.stack[1]+1, s.stack[1]+2]))
                require(a.anchors(a.missing) == b.anchors(b.missing))
                require(a.words[a.stack[1]+1:a.stack[1]+3] == b.words[b.stack[1]+1:b.stack[1]+3])
                require(all(s.words[s.stack[1]+2] == "<-" for s in (a, b)))
                return "r-suite-setup"
    if at_top and not a.start and a.right == "(":
        short, long = sorted((a, b), key=lambda s: len(s.tokens))
        op = short.stack[0]
        require(op == 3 and short.words[1:3] == ["<-", "data.frame"] and op == len(short.words)-1)
        require(short.anchors(range(4)) == long.anchors(range(len(long.words)-4, len(long.words))))
        body = long.source[:long.tokens[-4].start]
        ts, pairs = r.tokenize(body)
        require(ts)
        r_edges.complete_functions(body, ts, pairs)
        return "r-definition-prefix"
    if at_top and not a.start and a.right == "{":
        require(all(s.words[1:4] == ["<-", "function", "("] for s in (a, b)))
    else:
        require(a.start and b.start)
    if not a.left and not a.right:
        u, v = member_list(a), member_list(b)
        require(u.keys() & v.keys())
        return "r-member-fields"
    if not a.left and a.right == "(" and a.words[a.stack[0]-1] == "c":
        require(a.stack[0] == 1 and b.stack[0] == 1 and a.words[0] == b.words[0])
    changed = set(), set()
    for i, j in zip(a.stack, b.stack, strict=True):
        if a.changed(a.tokens[i]) or b.changed(b.tokens[j]):
            changed_group(a, b, i, j)
            changed[0].add(i)
            changed[1].add(j)
    require(signature(a, changed[0]) == signature(b, changed[1]))
    return "r-anchored-frame"


def terminal(a, b):
    """Preserve final-line-only changes and complete declarations after a shared close."""
    require(a.left and a.left == b.left and not a.right and not b.right)
    for s in (a, b):
        check_ends(s.words)
        require(s.words[-1] not in INCOMPLETE)
    if a.words == b.words:
        require(a.missing == b.missing)
        return "r-final-reflow"
    require(a.anchors(a.missing) == b.anchors(b.missing))
    short, long = sorted((a, b), key=lambda s: len(s.words))
    require(long.words[:len(short.words)] == short.words)
    if short.missing[-1] != len(short.words)-1:
        require(short.left == ")" and short.missing == [0] and short.words[1] == "{"
                and short.pairs[1] == len(short.words)-1)
    stop = long.tokens[len(short.words)-1].end
    require(long.source[stop:].startswith("\n") and all(long.changed(t) for t in long.tokens[len(short.words):]))
    body = long.source[stop+1:]
    tokens, pairs = r.tokenize(body)
    if short.left.endswith("})"):
        require(short.line(-1) == "})" and any(w.startswith("expect_") for w in short.words))
        require(r_extensions.complete_tests(body, tokens, pairs))
        return "r-test-suffix"
    require(short.left.endswith("}") or short.left.endswith("}))"))
    if len(tokens) == 1 and tokens[0].text == "NULL" and "#' @import" in body:
        return "r-import-suffix"
    # Validate top-level definitions using the same formal checks for = and <-.
    for i, t in enumerate(tokens):
        if i and t.text == "=" and tokens[i-1].start == body.rfind("\n", 0, tokens[i-1].start)+1:
            tokens[i] = t._replace(text="<-")
    r_edges.complete_functions(body, tokens, pairs)
    return "r-function-suffix"
