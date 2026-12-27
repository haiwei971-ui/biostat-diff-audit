"""Last-resort paired token frames for cropped R code.

Only supply delimiters at the two margins. Never rewrite a token in the
interior or allow a synthetic call to supply a rule argument.
"""
from bisect import bisect_right
from dataclasses import replace
import re

from . import r_edges, r_guards, r_rules as r
from .r_edges import require

CHECKS = {
    "r-shared-frame": "Verify the clipped R block and the placement of the edit in the complete source.",
    "r-field-frame": "Verify the missing caller, argument names and defaults in the full source.",
    "r-declaration-frame": "Check the edited function or control boundary and the scope of the following statements.",
    "r-plot-frame": "Check the omitted plot layers and any group or data selection in the complete expression.",
    "r-literal-frame": "Check the full quoted text or embedded example. Do not execute example contents.",
    "r-test-transition": "Check the enclosing test, guard placement and any changed test title across the cut.",
    "r-seed-scope": "Check seed placement in both test bodies. The omitted lines may cross a test boundary.",
    "r-seed-condition": "Confirm the enclosing condition and whether the duplicate seed runs on this branch.",
}

TEST = {"test_that", "test_with_dir"}
OPS = (r.CONTINUE - {","}) | r.PIPES | {"::", ":::", "^", ":", "~", "@"}


def side(source, first, edits):
    require(len(source) <= 48000)
    lines = source.split("\n")
    changed = {n-first for n in edits}
    common = [n for n in range(len(lines)) if n not in changed]
    require(len(common) >= 3)
    offsets = [i for i, c in enumerate(source) if c == "\n"]
    ordinal = {n: k for k, n in enumerate(common)}

    def line(t):
        return bisect_right(offsets, t.start)

    def anchor(t):
        n = line(t)
        require(n in ordinal)
        return ordinal[n], t.start-(offsets[n-1]+1 if n else 0), t.text

    tokens = list(r.lex(source))
    require(0 < len(tokens) <= 4096)
    # An initial raw string could itself be the tail of a clipped literal.
    require(not any("\n" in t.text and t.text[0] not in ("'", '"') for t in tokens))
    missing, stack, matched = r_edges.delimiters(tokens)
    require((not missing or first > 1) and max(len(missing), len(stack)) <= 12)
    s = r_edges.Side(source, tokens, 0, len(source), lambda t: line(t) in changed,
                     anchor, missing, stack, matched, None)
    # Check interior operators even when a delimiter will be supplied outside.
    for i, word in enumerate(s.words):
        if i and word in (")", "}", "]", ","):
            require(s.words[i-1] not in OPS)
        if word == "function" and i+1 in s.pairs and s.pairs[i+1] > i+2 and s.changed(tokens[i]):
            s.fields(i+2, s.pairs[i+1], formal=True)
        if word in ("if", "for", "while", "function"):
            require(i+1 < len(tokens))
            require(s.words[i+1] == "(")
            if word != "function":
                require(s.pairs.get(i+1) != i+2)
    edited = [t.text for t in tokens if s.changed(t)]
    if edited:
        last = edited[-1]
        if last in OPS:
            require(last in r.PIPES | {"+", "&", "|", "$"} and any(not s.changed(t) for t in tokens))
            k = max(i for i, t in enumerate(tokens) if s.changed(t))
            require(k+1 < len(tokens) and s.words[k+1] not in (OPS - {"!"}) | {")", "}", ","})
            if last == "$":
                require(r.field_name(s.words[k+1:k+2]) and k+2 in s.pairs)
    if first > 1:
        require(0 not in changed)
    for op in stack:
        if s.words[op] == "(" and op and s.words[op-1] in (r.CALLS | {"Surv","coxph","survfit","survreg"}):
            require(not any(s.changed(t) for t in tokens[op-1:]))
    r_guards.guards(s)
    return s


def extract_side(s, start, extract):
    prefix = "".join(r.PAIRS[x] for x in reversed(s.left))
    suffix = "".join(r.CLOSERS[x] for x in reversed(s.right))
    if s.words[-1] == "," and not s.stack:
        prefix, suffix = "(" + prefix, suffix + ")"
    if s.words[-2:] in (["&", "&"], ["|", "|"]):
        suffix = " TRUE" + suffix
    elif s.words[-1] in r.PIPES:
        suffix = ".__tail__()" + suffix
    elif s.words[-1] in {"+", "<-"}:
        suffix = " NULL" + suffix
    return extract(prefix + s.source + "\n" + suffix, start)


def test_headers(s):
    headers = []
    for k, name in enumerate(s.words):
        if name not in TEST or s.words[k+1:k+2] != ["("]:
            continue
        start = k-2 if k >= 2 and s.words[k-1] == "::" else k
        require(start == k or (s.words[start] == "testthat" and name == "test_that"))
        require(s.words[k+3:k+5] == [",", "{"] and r.text_literal(s.words[k+2:k+3]))
        require([t.text for t in r.lex(s.line(k))] == s.words[start:k+5])
        if k+1 in s.pairs:
            require(s.pairs.get(k+4) == s.pairs[k+1]-1)
        else:
            require(k+1 in s.stack and k+4 in s.stack)
        headers.append(k)
    return headers


def suite(a, b, h):
    require(a.left in ("", "})", "))})", "}})") and a.right in ("", "({", "({{"))
    require(a.left or a.right)
    headers = [test_headers(s) for s in (a, b)]
    require(any(headers))
    for s, starts in zip((a,b), headers):
        if s.missing:
            k = s.missing[-1]
            require(s.line(k) == "})" and s.words[k-1] == "}")
        if s.stack:
            require(s.stack[0]-1 in starts)
            if len(s.stack) == 3:
                op = s.matched.get(s.stack[2]-1)
                require(op and s.words[op-1] in ("function", "for", "if"))
        require(s.words[-1] not in OPS | {","})
        for i, name in enumerate(s.words):
            if name == "skip" and s.changed(s.tokens[i]):
                require(i+1 in s.pairs and r.text_literal(s.words[i+2:s.pairs[i+1]]))
    if a.right and a.left != "}})":
        old, new = [[s.words[k+2] for k in starts] for s, starts in zip((a, b), headers)]
        if old != new:
            # A title-only replacement needs a visible RNG state reference
            # or a complete inserted suite adjacent to the cropped body.
            if len(old) == len(new):
                require(len(old) == 1 and all(".Random.seed" in s.words for s in (a, b)))
            elif h.old_start != 1 or h.new_start != 1:
                require(old[-1:] == new[-1:])
    if a.left == "}})" and not a.right:
        require(h.heading.startswith("test_that(") and a.anchors(a.missing[:1]) == b.anchors(b.missing[:1]))
    elif not all(headers):
        # Only complete test additions/removals beyond a shared test end.
        require(not a.right and a.anchors(a.missing) == b.anchors(b.missing))
        for s in (a, b):
            k = s.missing[-1]+1
            if k == len(s.words):
                continue
            require(all(s.changed(t) for t in s.tokens[k:]))
            while k < len(s.words) and s.words[k] in r.ENVIRONMENT:
                k = s.pairs[k+1]+1
            require(k < len(s.words))
            known = set(test_headers(s))
            while k < len(s.words):
                require(k in known)
                k = s.pairs[k+1]+1
    else:
        require(a.stack and b.stack and a.words[a.stack[0]-1] == b.words[b.stack[0]-1])
        if a.words[a.stack[0]-1] == "test_with_dir":
            require(a.anchors(a.stack) == b.anchors(b.stack))
    return "r-test-transition"


def check_margin(s, k):
    """A common edge has an ordinal and column. An edited opener needs a named owner."""
    w = s.words
    if w[k] == "(":
        require(k > 0)
        name = w[k-1]
        require((r.field_name([name]) or name in {"function", "if", "for", "while"})
                and name not in r.CALLS | {"Surv", "survfit", "coxph", "survreg"})
        return name
    if w[k] == "{":
        if k and w[k-1] == "else":
            return "else"
        if k-1 in s.matched:
            op = s.matched[k-1]
            require(op > 0 and w[op-1] in {"if", "for", "while", "function", chr(92)})
            if w[op-1] in ("function", chr(92)):
                if op+1 < k-1:
                    s.fields(op+1, k-1, formal=True)
                return "function"
            return w[op-1]
        require(k and w[k-1] in (",", "(", "repeat"))
        return w[k-1]
    return w[k]


def interior_list(s):
    """A truncated field list needs complete values and unique names."""
    w = s.words
    args, fields = r.arguments(w, 0, len(w), s.pairs)
    require(all(fields.values()) and not {"tolerance", "na.rm"} & fields.keys())
    require(not any(t.text == "seed" and s.changed(t) for t in s.tokens))
    if len(s.pairs) >= 2:
        return
    require(len(fields) >= 4 and not any(v == ("NULL",) for v in fields.values()))
    if args:
        require(all(a[:3] == ("!", "!", "!") and r.field_name(a[3:]) for a in args))


def frame(a, b, h):
    """Match the surviving context and validate edited edges independently."""
    require(a.left or a.right or a.words[-1] == b.words[-1] in r.PIPES | {","})
    terminal = False
    # A normal interior hunk has three context lines on each side.
    for source, edits, first in ((h.old, h.removed, h.old_start), (h.new, h.added, h.new_start)):
        if edits:
            require(first == 1 or min(edits) >= first+3)
            if max(edits) > first+source.count("\n")-3:
                # No synthetic suffix at a possible file end. A heading is
                # corroboration only. Both bodies must close on their own.
                require(h.heading and a.left and not a.right and max(len(a.words), len(b.words)) >= 10)
                terminal = True
    if a.words[-1] != b.words[-1]:
        require(not any(s.words[-1] in OPS | {","} for s in (a,b))
                or {a.words[-1],b.words[-1]} == {"(", ","} and a.right.endswith("("))
    changed_edge = False
    for i, j in zip(a.missing+a.stack, b.missing+b.stack, strict=True):
        if not a.changed(a.tokens[i]) and not b.changed(b.tokens[j]):
            require(a.anchors([i]) == b.anchors([j]))
        else:
            changed_edge = True
            x, y = check_margin(a, i), check_margin(b, j)
            require(x == y or {x, y} in ({"suppressWarnings", "suppressMessages"},
                                           {"expect_error", "expect_snapshot"}))
    plot = False
    for s in (a, b):
        w = s.words
        if "test_that" in w:
            if w[:3] == ["test_that", "(", "paste0"]:
                require(s.pairs.get(3) == 5 and r.text_literal(w[4:5]) and w[6:8] == [",", "{"])
            else:
                test_headers(s)
        if s.left == s.right == "" and w[-1] == ",":
            # A bare list of unnamed fields has no evidence of a caller.
            interior_list(s)
        if s.left == ")" and not s.right and w[-1] == ",":
            require(len(s.pairs) >= 2 or "function" in w)
        if s.left == ")" and s.right == "{" and s.words[:2] == ["c", "("]:
            require(not any(r.text_literal([t]) for t in w[:s.missing[0]]))
        if s.stack and s.stack[0] > 0 and w[s.stack[0]-1] == "c" and not s.left:
            require(not any(r.text_literal([t]) for t in w[s.stack[0]+1:]) or len(s.pairs) >= 2)
        if s.left and w[0] == "break":
            require("<-" not in w)
        for i, word in enumerate(w):
            if word == "skip" and s.changed(s.tokens[i]):
                require("if" in w or "test_that" in w)
            if word == "{" and i and w[i-1] == ")" and i-1 in s.matched and s.matched[i-1]:
                require(w[s.matched[i-1]-1] in {"function", "if", "while", "for", chr(92)})
        if w[-1] in OPS:
            require(not s.changed(s.tokens[-1]))
            if w[-2:] in (["&","&"], ["|","|"]):
                require(s.right.endswith("(") and s.words[s.stack[-1]-1] == "if")
            elif w[-1] == "+":
                require(len(w) > 1 and (w[-2] == ")" or r.field_name(w[-2:-1]))
                        and any(t.startswith(("gg", "geom_", "aes", "scale_", "theme", "expect_doppelganger"))
                                for t in w))
                plot = True
            else:
                require(w[-1] in r.PIPES or (w[-1] == "<-" and (not s.stack or a.words == b.words)))
        if w[-1] == ",":
            require(not s.stack or s.right.endswith("("))
        if any(t in TEST for t in w):
            require(len(s.tokens) >= 10)
    if terminal and a.left.endswith("})"):
        return "r-test-transition"
    if plot:
        return "r-plot-frame"
    if changed_edge:
        return "r-declaration-frame"
    if ")" in a.left or "(" in a.right or a.words[-1] == ",":
        return "r-field-frame"
    return "r-shared-frame"


def literal_frame(h, extract):
    """Only a shared literal boundary, never an edited quote, can be completed."""
    require(min(h.old_start, h.new_start) > 1)
    left, right = h.old.split("\n"), h.new.split("\n")
    require(min(len(left), len(right)) >= 6)
    if left[0] == right[0] and left[0].strip().startswith("```{{r "):
        # A fenced R example in a source string. Require an options-only block.
        for lines in (left, right):
            tokens, pairs = r.tokenize("\n".join(lines[1:]))
            w = [t.text for t in tokens]
            require(w[:2] == ["options", "("] and pairs.get(1) == len(w)-1)
            args, fields = r.arguments(w, 2, len(w)-1, pairs)
            require(not args and fields and all(r.text_literal(v) or v in (("TRUE",), ("FALSE",))
                                                for v in fields.values()))
        return [], [], "r-literal-frame", None
    if left[:3] == right[:3] and left[0].strip() == '"' and left[2].strip() == "expect_snapshot(":
        require(h.heading.startswith("test_that("))
        corrected = replace(h, old='"'+h.old, new='"'+h.new)
    else:
        require(left[-3:] == right[-3:])
        # Only support an unchanged message or embedded documentation fixture.
        message = left[-2].strip() == "stop(" and re.fullmatch(r'\s*"[^"\\]+', left[-1])
        fixture = any(re.search(r'roc_proc_text\(\w+\(\),\s*"$', row) for row in left[-3:])
        require(message or (fixture and h.heading.startswith("test_that(")))
        corrected = replace(h, old=h.old+'"', new=h.new+'"')
    for text, start, edits in ((h.old,h.old_start,h.removed),(h.new,h.new_start,h.added)):
        require(all(start+3 <= n <= start+text.count("\n")-3 for n in edits))
    a = side(corrected.old, h.old_start, h.removed)
    b = side(corrected.new, h.new_start, h.added)
    require(a.left == b.left and a.right == b.right and a.words[-1] not in OPS and b.words[-1] not in OPS)
    for s in (a, b):
        for t in s.tokens:
            if "\n" in t.text and s.changed(t):
                first, edits = (h.old_start,h.removed) if s is a else (h.new_start,h.added)
                line = first+s.source.count("\n",0,t.start)
                require(all(n in edits for n in range(line,line+t.text.count("\n")+1)))
    return (extract_side(a, h.old_start, extract), extract_side(b, h.new_start, extract),
            "r-literal-frame", None)


def recover(h, extract):
    try:
        a = side(h.old, h.old_start, h.removed)
        b = side(h.new, h.new_start, h.added)
    except SyntaxError:
        return literal_frame(h, extract)
    # Shared complete multiline literals can stay opaque, even after a
    # change to the name of the argument receiving the literal.
    require([t.text for t in a.tokens if "\n" in t.text] ==
            [t.text for t in b.tokens if "\n" in t.text])
    if a.left == "})" and a.right == "({" and not b.left and not b.right:
        require(h.heading.startswith("test_that(") and test_headers(a) and not test_headers(b))
        require(a.stack[0] == a.missing[-1]+2 and all(a.changed(a.tokens[k]) for k in a.missing+a.stack))
        require(all(s.words[-1] not in OPS for s in (a, b)))
        old, new = extract_side(a, h.old_start, extract), extract_side(b, h.new_start, extract)
        require(not old and not new)
        return old, new, "r-test-transition", None
    require((a.left, a.right) == (b.left, b.right))
    try:
        method = suite(a, b, h)
    except SyntaxError:
        method = frame(a, b, h)
    old = extract_side(a, h.old_start, extract)
    new = extract_side(b, h.new_start, extract)
    return old, new, method, None


def adjacent(a, b):
    gap = b.old_start - a.old_start - a.old.count("\n") - 1
    return 0 < gap <= 32 and gap == b.new_start - a.new_start - a.new.count("\n") - 1


def renamed_seeds(previous, current, index, match):
    """A visible title replacement can separate otherwise identical seed calls."""
    h, tail = previous.hunk, current.hunk
    require(adjacent(h, tail) and current.method == "r-test-transition")
    names = []
    for body, start, edits in ((h.old, h.old_start, h.removed), (h.new, h.new_start, h.added)):
        s = side(body, start, edits)
        require(s.right == "({" and len(edits) == 1)
        op, _ = s.stack
        require(op-1 in test_headers(s) and s.words[op-1] == "test_that" and s.changed(s.tokens[op]))
        names.append(s.words[op+1])
    require(names[0] != names[1] and [t.text for t in r.lex(tail.heading)] ==
            ["test_that", "(", names[0], ",", "{"])
    scoped = []
    for body, start, edits, facts, name in (
            (tail.old, tail.old_start, tail.removed, current.before, names[0]),
            (tail.new, tail.new_start, tail.added, current.after, names[1])):
        s = side(body, start, edits)
        require(s.left == "}})" and not s.stack)
        end = start + body.count("\n", 0, s.tokens[s.missing[-2]].start)
        candidates = [f for f in facts if f.rule == "BSA-07" and f.key == ((),) and f.end < end]
        require(candidates and all(f.start in edits for f in candidates))
        selected = {id(f) for f in candidates}
        scoped.append([replace(f, key=(((name,),),)) if id(f) in selected else f for f in facts])
    current.before, current.after = scoped
    current.matches = list(match(*scoped, tail))
    current.evidence, current.peer_hunks = "r-seed-scope", (index,)


def conditional_seeds(p, match):
    """A truncated Git heading is a reason for caution, never proof of execution."""
    h = p.hunk
    if not h.heading.startswith("if") or not any(f.rule == "BSA-07" for f in p.before+p.after):
        return
    require(not (p.scope or p.evidence) and len(p.before)+len(p.after) <= 64)
    tokens = list(r.lex(h.heading))
    require([t.text for t in tokens[:2]] == ["if", "("] and
            [t.text for t in tokens[-2:]] in (["&", "&"], ["|", "|"]))
    missing, stack, _ = r_edges.delimiters(tokens)
    require(not missing and stack == [1])
    # Restrict to a repeated standalone seed with a surviving identical site.
    changed = [f for fs, edits in ((p.before,h.removed), (p.after,h.added))
               for f in fs if f.rule == "BSA-07" and f.start in edits]
    require(len(changed) == 1 and changed[0].value is not None and changed[0].key == ((),))
    def standalone(text):
        ts, pairs = r.tokenize(text)
        w = [t.text for t in ts]
        op = 3 if w[:2] == ["base", "::"] else 1
        return w[op-1:op+1] == ["set.seed", "("] and pairs.get(op) == len(w)-1

    def mark(fs, edits, text, start):
        seeds = [f for f in fs if f.rule == "BSA-07"]
        require(any(f.start not in edits for f in seeds))
        lines = text.split("\n")
        require(all(f.start == f.end and f.key == changed[0].key and f.value == changed[0].value
                    and lines[f.start-start].startswith((" ", "\t"))
                    and standalone(lines[f.start-start]) for f in seeds))
        return [replace(f, value=None) if f in seeds else f for f in fs]
    before = mark(p.before, h.removed, h.old, h.old_start)
    after = mark(p.after, h.added, h.new, h.new_start)
    require(all(f.rule == "BSA-07" for f in before+after))
    p.matches = list(match(before, after, h))
    p.evidence = "r-seed-condition"
    p.method = p.method or "r-heading-check"


def resolve(parts, match):
    for i, part in enumerate(parts):
        try:
            if i and part.method == "r-test-transition":
                renamed_seeds(parts[i-1], part, i-1, match)
            conditional_seeds(part, match)
        except (SyntaxError, RecursionError, ValueError, IndexError, KeyError):
            continue
