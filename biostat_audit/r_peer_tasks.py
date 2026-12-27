"""Cross-hunk evidence for manual review of a cropped R function or member.

Each hint needs a separate visible use or definition. Nothing here establishes
the identity of the hidden caller, resolves an R name or executes a helper.
"""
import re

from . import r_rules as r
from .r_edges import complete_functions, delimiters, require
from .r_peers import words


CHECKS = {
    "extracted-helper": "Compare the original return expression and side effects. Check the added helper's arguments at the linked call.",
    "route-builder": "Verify path segments, encoding, version and response shape at every receiver of the new path helper.",
    "member-fallback": "Check the setter default and getter fallback on initialized and unset instances, including interactive sessions.",
}


def single_peer(parts, indices):
    require(len(indices) == 1 and not parts[indices[0]].matches)
    return tuple(indices)


def includes(seq, fragment):
    return any(seq[k:k+len(fragment)] == fragment for k in range(len(seq)-len(fragment)+1))


def extracted(i, parts, edits):
    """A retained computation, explicit return and one new helper with a visible caller."""
    h = parts[i].hunk
    tokens = list(r.lex(h.new))
    missing, stack, _ = delimiters(tokens)
    require(missing and not stack and tokens[missing[-1]].text == "}")
    tail = h.new[tokens[missing[-1]].end:]
    ts, pairs = r.tokenize(tail)
    names = complete_functions(tail, ts, pairs)
    require(len(names) == 1)
    name = names[0]
    formals = [t.text for t in ts[4:pairs[3]]]
    require(formals and len(formals) % 2 and all(t == "," for t in formals[1::2])
            and all(r.field_name([v]) for v in formals[::2]))
    x, y = edits[i]
    require(x and r.field_name(y[:1]) and y[1:2] == ["<-"] and y[2:2+len(x)] == x)
    boundary = [y[0], "}", name, "<-", "function", "("]
    remaining = y[2+len(x):]
    require(includes(remaining, boundary))
    # Only one intervening diagnostic call with a literal message qualifies.
    end = remaining.index("}")
    observer = remaining[:end-1]
    require(remaining[end-1:end-1+len(boundary)] == boundary and r.field_name(observer[:1])
            and observer[1:2] == ["("] and observer[-1:] == [")"])
    message = observer[2:-1]
    if message[:2] == ["c", "("] and message[-1:] == [")"]:
        message = message[2:-1]
        if len(message) == 3 and r.text_literal(message[:1]) and message[1] == "=":
            message = message[2:]
    require(r.text_literal(message))
    call = [name, "(", *formals, ")"]
    peers = []
    for j, (old, new) in enumerate(edits):
        if j == i:
            continue
        require(name not in old)
        if name in new:
            require(new.count(name) == 1 and includes(new, call))
            # Require the complete call on its own added physical line.
            other = parts[j].hunk
            lines = other.new.split("\n")
            require(any(words(lines[n-other.new_start]) == call for n in other.added))
            peers.append(j)
    return "extracted-helper", single_peer(parts, peers)


def route_calls(seq):
    """Only complete sibling calls, with no tokens left between them."""
    ts, pairs = r.tokenize(" ".join(seq))
    require([t.text for t in ts] == seq)
    out = []
    k = 0
    while k < len(seq):
        require(seq[k] in ("GET", "POST", "POST_JSON", "PUT", "DELETE") and seq[k+1] == "(")
        end = pairs[k+1]
        args, kwargs = r.arguments(seq, k+2, end, pairs)
        require(not kwargs and 3 <= len(args) <= 5 and all(r.field_name(a) for a in args[:2]+args[3:]))
        out.append(((seq[k], *args[:2], *args[3:]), args[2]))
        k = end+1
    return out


def routes(i, parts, edits):
    old, new = (route_calls(seq) for seq in edits[i])
    require(2 <= len(old) == len(new) <= 16)
    helpers = set()
    for (source, path), (target, call) in zip(old, new, strict=True):
        require(source == target)
        if path[:2] == ("file.path", "(") and path[-1:] == (")",):
            path = path[2:-1]
        literal = r.text_literal(path)
        require(literal and literal.startswith("/") and call[1:2] == ("(",) and call[-1:] == (")",)
                and r.field_name(call[:1]))
        segments = literal[1:].split("/")
        require(all(re.fullmatch(r"[a-zA-Z0-9_-]+", s) for s in segments))
        args = call[2:-1]
        require(len(args) == 2*len(segments)-1 and all(t == "," for t in args[1::2])
                and [r.text_literal([v]) for v in args[::2]] == segments)
        helpers.add(call[0])
    require(len(helpers) == 1)
    name, = helpers
    definition = [name, "<-", "function", "(", "...", ")", "{", "paste", "(", '""',
                  ",", "...", ",", "sep", "=", '"/"', ")", "}"]
    peers = [j for j,(a,b) in enumerate(edits) if j != i and includes(b, [name, "<-"])]
    linked = single_peer(parts, peers)
    old, body = edits[linked[0]]
    require(not old and includes(body, definition) and body.count(name) == 1)
    require(not any(includes(seq, [name, "="]) for pair in edits for seq in pair))
    return "route-builder", linked


def fallback(i, parts, edits):
    """An interactive default and no-argument fallback both become one flag."""
    h = parts[i].hunk
    a, b = words(h.old), words(h.new)
    require("R6Class" in h.heading and a.count("function") == 2)
    if a[-1:] == b[-1:] == [","]:
        a, b = a[:-1], b[:-1]
    require(a[1:4] == ["=", "function", "("] and a[5:11] == ["=", "interactive", "(", ")", ")", "{"])
    field, flag = a[4], b[6]
    require(r.field_name([field]) and flag in ("TRUE", "FALSE"))
    require(includes(a, ["private", "$", field, "<-", "isTRUE", "(", field, ")"]))
    require(a[-14:-5] == ["(", ")", "{", "private", "$", field, "%", "|", "|"] and a[-5] == "%")
    helper = a[-4]
    require(r.field_name([helper]) and a[-3:] == ["(", ")", "}"])
    require(b == a[:6]+[flag]+a[9:-4]+[flag, "}"])
    deleted = [helper, "<-", "function", "(", ")", "{", "interactive", "(", ")", "}"]
    peers = [j for j, (x, y) in enumerate(edits) if j != i and x == deleted and not y]
    return "member-fallback", single_peer(parts, peers)


def match(i, parts, edits):
    p = parts[i]
    if p.method == "r-function-split":
        return extracted(i, parts, edits)
    if p.method == "r-member-fields":
        old, new = edits[i]
        if old[:1] == new[:1] and old[1:2] == ["("]:
            return routes(i, parts, edits)
        if "interactive" in old and "private" in old:
            return fallback(i, parts, edits)
