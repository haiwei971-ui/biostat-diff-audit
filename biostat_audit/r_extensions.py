"""Additional paired R boundaries. Each recognizer checks both sides of an edit."""
from . import r_rules as r, r_sequences
from .r_edges import complete_functions, delimiters, require

HIDDEN = "Enclosing call outside this hunk. Check the changed arguments"


def terminal(short, long):
    """After a shared top-level close, accept only whole definitions or tests."""
    require(len(short) >= 2 and long[:len(short)] == short)
    common = list(r.lex("\n".join(short)))
    missing, stack, _ = delimiters(common)
    left = "".join(common[i].text for i in missing)
    require(not stack and missing and missing[-1] == len(common)-1)
    source = "\n".join(long[len(short):])
    tokens, pairs = r.tokenize(source)
    if left == "}" and short[-1].rstrip() == "}" and len(common) > 1 and not tokens:
        return "{"
    if left == "}}" and short[-2].strip() == "}" and short[-1] == "}":
        w = [t.text for t in tokens]
        if len(w) == 3 and r.field_name(w[:1]) and w[1] == "<-" and r.number(w[2]) is not None:
            return "{{"
    if left in ("})", "))})") and len(short) >= 3 and tokens:
        if ((left == "})" and [s.strip() for s in short[-2:]] == ["}", ")"])
                or (left == "))})" and short[-1] == "})" and missing == list(range(4)))):
            require(complete_tests(source, tokens, pairs))
            return "".join(r.PAIRS[c] for c in reversed(left))
    if left == ")}" and short[-1] == "}" and tokens:
        r_sequences.check_ends([t.text for t in tokens])
        complete_functions(source, tokens, pairs)
        return "{("
    if left == "}" and short[-1] == "" and short[-2] == "}" and len(common) >= 2:
        r_sequences.check_ends([t.text for t in tokens])
        complete_functions(source, tokens, pairs)
        return "{"
    if not source.strip() and left in ("}", ")", "})") and short[-1].strip() == left and len(common) > 1:
        return "".join(r.PAIRS[t] for t in reversed(left))
    if left in ("}}", "))}") and short[-1].rstrip() == "}":
        r_sequences.check_ends([t.text for t in tokens])
        require(len(short) >= 3 and (short[-2].strip() == left[:-1] or
                (left == "}}" and short[0].strip() == "}" and common[1].text == "invisible")))
        complete_functions(source, tokens, pairs)
        return "".join(r.PAIRS[c] for c in reversed(left))
    if left == "}))":
        require(short[-1].rstrip() == ")" and short[-2].strip() == "})" and len(common) > 3
                and common[0].text.startswith("expect_") and missing == list(range(len(common)-3, len(common))))
        w = [t.text for t in tokens]
        require(w[:2] == ["skip_if_not_installed", "("] and pairs.get(1) == 3
                and r.text_literal(w[2:3]) is not None and len(w) > 4)
        complete_tests(source, tokens, pairs, 4)
        return "(({"
    if left == "}}":
        require(short[-1].strip() == "" and len(short) >= 3 and short[-2].rstrip() == "}")
        return r_sequences.control_tail(common, missing, tokens, pairs)
    require(left in ("}", "})", ")})", "})})"))
    if left == "})})":
        require(missing == list(range(len(common)-4, len(common))) and short[-2].strip() == "})")
    require(short[-1].rstrip() == ("}" if left == "}" else "})"))
    w = [t.text for t in tokens]
    require(w)
    if left == "}":
        complete_functions(source, tokens, pairs)
    else:
        complete_tests(source, tokens, pairs)
    return "".join(r.PAIRS[c] for c in reversed(left))


def complete_tests(source, tokens, pairs, i=0):
    w = [t.text for t in tokens]
    r_sequences.check_ends(w)
    titles = []
    while i < len(w):
        require(tokens[i].start == source.rfind("\n", 0, tokens[i].start)+1)
        if w[i:i+2] == ["testthat", "::"]:
            i += 2
        require(w[i:i+2] == ["test_that", "("] and w[i+3:i+5] == [",", "{"]
                and r.text_literal(w[i+2:i+3]) is not None and pairs[i+1] == pairs[i+4]+1)
        titles.append(w[i+2])
        i = pairs[i+1]+1
    return titles


def inserted_run(hunk, left, right):
    """The common test close may align with the earlier of two test ends."""
    short, long, start, edits = ((left, right, hunk.new_start, hunk.added) if hunk.added
                                 else (right, left, hunk.old_start, hunk.removed))
    require(len(short) >= 3 and short[-1] == "})" and short[-2].strip() == ")")
    first = len(short)-1
    require(long[:first] == short[:-1] and min(edits) == start+first)
    close = next((k for k in range(first, len(long)) if start+k not in edits), None)
    require(close and long[close] == "})" and close+1 < len(long))
    nodes = list(r.lex("\n".join(short)))
    missing, stack, _ = delimiters(nodes)
    require(not stack and [nodes[k].text for k in missing] == [")", "}", ")"])
    body, _ = r.tokenize("\n".join(long[first:close]))
    require(body)
    r_sequences.check_ends([t.text for t in body])
    source = "\n".join(long[close+1:])
    tokens, pairs = r.tokenize(source)
    require(complete_tests(source, tokens, pairs))
    return "({("


def split_tail(hunk, left, right):
    """Both sides end on the same close, with complete definitions after it on one side."""
    require(min(hunk.old_start, hunk.new_start) > 1)
    if bool(hunk.removed) != bool(hunk.added):
        return inserted_run(hunk, left, right)
    require(hunk.removed and hunk.added)
    def sections(lines, start, edits):
        require(start not in edits)
        stop = len(lines)
        while stop and start+stop-1 in edits:
            stop -= 1
        require(stop >= 3)
        return lines[:stop], "\n".join(lines[stop:])
    a, x = sections(left, hunk.old_start, hunk.removed)
    b, y = sections(right, hunk.new_start, hunk.added)
    require(bool(x.strip()) != bool(y.strip()) and a[-1] == b[-1] and a[0] == b[0])
    source = x if x.strip() else y
    ts, pairs = r.tokenize(source)
    require(ts)
    if a[-1] == "}":
        r_sequences.check_ends([t.text for t in ts])
        complete_functions(source, ts, pairs)
        for base in (a, b):
            require(base[0].strip().startswith("if (") and base[-2].strip() == "}")
            tokens = list(r.lex("\n".join(base)))
            missing, stack, _ = delimiters(tokens)
            require(not stack and missing == [len(tokens)-1])
            r_sequences.check_ends([t.text for t in tokens])
        return "{"
    require(a[-1] == "})" and a[0].strip() == ")")
    titles = []
    for base in (a, b):
        require(base[1] == "})")
        body = "\n".join(base[2:])
        nodes, groups = r.tokenize(body)
        require(nodes)
        titles.append(complete_tests(body, nodes, groups)[-1])
    require(titles[0] == titles[1])
    complete_tests(source, ts, pairs)
    return "({("


def signature(s):
    """Visible named function with a cropped body or a nested default."""
    require(s.left in ("", "}"))
    i = s.missing[0]+1 if s.left else 0
    common = s.leading(s.missing)
    if s.right == "{":
        require(len(s.functions(i)) == 1)
        end = s.stack[0]-1
        require(s.tokens[end+1].end <= s.stop and end+2 < len(s.tokens))
        fixed = s.fields(i+4, end, formal=True) if end > i+4 else ()
        if len(fixed) >= 2 and not any(s.changed(t) for t in s.tokens[i:i+4]):
            return common, s.leading(range(i, i+4)), fixed
        # Reflowed declarations must have identical tokens.
        return common, s.words[i:end+2]
    require(not s.left and s.right == "((" and s.stack[0] == 3 and r.field_name(s.words[:1])
            and s.words[1:4] == ["<-", "function", "("])
    op = s.stack[1]
    require(op > 8 and s.words[op-4] == "," and r.field_name(s.words[op-3:op-2])
            and s.words[op-2:op] == ["=", "list"] and s.words[-1] == ",")
    fixed = s.fields(4, op-4, formal=True)
    require(len(fixed) >= 2 and s.fields(op+1, len(s.words)-1))
    return s.leading(range(4)), fixed, s.trailing(range(op-3, len(s.words)))


def literals(s):
    """Middle of a named literal list, or a complete literal constructor."""
    w = s.words
    if not s.left:
        require(not s.right and w[-1] == "," and s.tokens[-1].start >= s.stop)
        start, end = 0, len(w)-1
        edge = s.trailing([-1])
    else:
        end = s.missing[0]-1
        require(w[1:2] == ["("] and s.pairs.get(1) == end)
        if s.right:
            require(w[0] == "c" and s.stack == [end+2])
        else:
            require(w[0] in ("representation", "list") and end+2 == len(w))
        start = 2
        edge = s.leading([0, 1]), s.trailing([end, end+1] + s.stack)
    fixed = s.fields(start, end)
    require(len(fixed) >= 2)
    args, named = r.arguments(w, start, end, s.pairs)
    require((args and not named) if s.right else (named and not args))
    require(all(r.text_literal(v) is not None for v in [*args, *named.values()]))
    return edge, fixed


def piped(s):
    """An unchanged pipe at the right edge must follow a complete visible verb."""
    w = s.words
    require(len(w) >= 3 and w[-1] in r.PIPES and w[-2] == ")" and len(w)-2 in s.matched)
    tail = s.trailing([-2, -1])
    if s.left == ")" and not s.right:
        end = s.missing[0]
        require(end > 4 and r.field_name(w[:1]) and w[1] == "=" and end+1 < len(w) and w[end+1] in r.PIPES)
        s.fields(0, end)
        op = 5 if w[3:4] == ["::"] else 3
        require(w[op] == "(" and s.pairs.get(op) == end-1 and r.field_name(w[op-1:op]))
        require(op == 3 or w[2] == "stats")
        return w[0], w[op-1], s.trailing(range(end, len(w)))
    require(s.right == "{" and s.left in ("", "}"))
    return tail, s.plain()


def pipelines(s):
    """Two arguments end in the same qualified verb. Their receiver may be cropped."""
    w = s.words
    end = s.missing[0]
    s.fields(0, end)
    args, named = r.arguments(w, 0, end, s.pairs)
    require(not named and len(args) == 2)
    split = len(args[0])
    require(w[:4] == ["dplyr", "::", "filter", "("] and 3 in s.pairs)
    j = s.pairs[3]+1
    require(j < split and w[j] in r.PIPES and w[j+1:j+5] == ["dplyr", "::", "pull", "("]
            and s.pairs.get(j+4) == split-1)
    k = split + 1
    while k < end and w[k] not in r.PIPES:
        require(r.field_name(w[k:k+1]) if (k-split) % 2 else w[k] == "$")
        k += 1
    require(k > split+1 and (k-split) % 2 == 0 and w[k:k+5] == [w[j], *w[:4]] and k+4 in s.pairs)
    last = s.pairs[k+4]+1
    s.fields(k+5, last-1)
    require(w[last:end] == w[j:split])
    fixed = s.leading(range(k+1)), s.anchors(range(last+1, end+1))
    if s.left == ")":
        require(not s.right and end == len(w)-1)
        return fixed
    require(s.left == ")})" and s.right.startswith("({") and s.missing[1:] == [end+1, end+2])
    op, brace = s.stack[:2]
    require(op == end+4 and brace == op+3 and w[op-1] == "test_that" and w[op+2] == ","
            and r.text_literal(w[op+1:op+2]) is not None)
    calls = []
    for opening in s.stack[2:]:
        require(w[opening] == "(" and r.field_name(w[opening-1:opening]))
        calls.extend([opening-1, opening])
    return fixed, s.anchors(range(end+1, brace+1)), s.anchors(calls)


def block_argument(s):
    """An anchored named block may end earlier or later within the same test."""
    end, brace, close = s.missing
    w = s.words
    require(r.field_name(w[:1]) and w[1:4] == ["=", "list", "("] and 3 in s.pairs)
    j = s.pairs[3]+1
    require(w[j:j+4] == [",", "expr", "=", "{"] and w[0] != "expr" and s.pairs.get(j+3) == end-1)
    require(brace+1 == close == len(w)-1 and s.line(close) == "})" and s.line(end) == ")")
    return s.leading(range(j+4)), s.trailing([brace, close])


def recognize(a, b):
    require((a.left, a.right) == (b.left, b.right) and a.open_pipe is None and b.open_pipe is None)
    if a.words[-1] in r.PIPES or b.words[-1] in r.PIPES:
        require(piped(a) == piped(b))
        return "r-pipe-tail", HIDDEN if a.left == ")" else None
    if a.left in ("", "}") and a.right in ("{", "(("):
        require(signature(a) == signature(b))
        return "r-signature", None
    if a.left == ")" and a.right == "{" and a.stack[0] == a.missing[0]+1:
        if a.words[:2] != ["c", "("]:
            require(a.leading(range(a.stack[0]+1)) == b.leading(range(b.stack[0]+1)))
            require(len(a.fields(0, a.missing[0], formal=True)) >= 2)
            return "r-body", None
    if a.left == ")})" and not a.right:
        require(block_argument(a) == block_argument(b))
        return "r-block-argument", HIDDEN
    if a.left in (")", ")})") and a.words[:2] == ["dplyr", "::"]:
        require(pipelines(a) == pipelines(b))
        return "r-paired-pipes", HIDDEN
    require(a.left in ("", ")") and a.right in ("", "{") and literals(a) == literals(b))
    return "r-literal-fields", HIDDEN if not a.left else None
