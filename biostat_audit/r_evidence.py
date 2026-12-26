"""Use bounded, verified R context to test an otherwise missing relationship."""
from . import r_rules as r
from .r_edges import delimiters, require


def candidate(part):
    """Only attach a location to a single unresolved dplyr join."""
    pending = [new for old, new, ambiguous in part.matches
               if not old and new and not ambiguous and new.rule == "BSA-13" and new.value is None]
    if (part.method == "r-context-edges" and not part.evidence and not part.scope
            and len(pending) == 1 and not part.hunk.removed):
        return pending[0]
    return None


def join_call(source, fact, first):
    """Only a complete, qualified join on its own line can supply an anchor."""
    require(fact.start == fact.end and first <= fact.start)
    line = source.split("\n")[fact.start-first]
    tokens, pairs = r.tokenize(line)
    w = [t.text for t in tokens]
    require(w[:2] == ["dplyr", "::"] and w[2:3] and w[2] in r.JOINS
            and w[3:4] == ["("] and pairs.get(3) == len(w)-1)
    return w


def locate_join(p, prefix, window, n, extract, match):
    h = p.hunk
    target = candidate(p)
    require(target and target.start in h.added)
    # Avoid selecting just the nearest of several preceding calls.
    require(sum(t.text in r.JOINS for t in r.lex(window)) == 1)
    tokens = list(r.lex(prefix))
    missing, stack, _ = delimiters(tokens)
    require([t.text for t in tokens[:2]] == ["if", "("] and not missing and len(stack) == 1
            and tokens[stack[0]].text == "{")
    first = h.old_start-n
    def restore(body, start):
        src = prefix+body
        ts = list(r.lex(src))
        closes, stack, _ = delimiters(ts)
        require(not stack and all(ts[k].text == "}" for k in closes))
        return extract("{"*len(closes)+src, start-n)

    before, after = restore(h.old, h.old_start), restore(h.new, h.new_start)
    matches = list(match(before, after, h))
    paired = [old for old, new, amb in matches if old and new == target and not amb]
    require(len(paired) == 1)
    old = paired[0]
    require(old.start < h.old_start and old.value is None and old.key == target.key
            and join_call(prefix, old, first) == join_call(h.new, target, h.new_start))
    # Preserve every other pairing, including ambiguous matches and deletions.
    require([(x, y, z) for x, y, z in matches if y != target] ==
            [(x, y, z) for x, y, z in p.matches if y != target] and len(matches) == len(p.matches))
    p.matches = matches
    p.before, p.after = before, after
    p.prefix_lines, p.evidence = n, "verified-join-location"
    p.evidence_lines = (old.start, target.start)


def verified_vector(prior, p, lines, limit):
    """Bridge only a gap of literal strings between adjacent vector fragments."""
    if not prior or prior.method != "r-text-vectors" or p.method != "r-arguments":
        return
    h = p.hunk
    start = prior.hunk.new_start+prior.hunk.new.count("\n")
    count = h.new_start-1-start
    if not (0 < count <= limit and not p.before and not p.after and not p.matches):
        return
    gap = "\n".join(lines[start:h.new_start-1])+"\n"
    for body in (h.old, h.new):
        w = [t.text for t in r.lex(gap+body)]
        require(w[-6:] == [")", ",", "stringsAsFactors", "=", "FALSE", ")"])
        items = w[:-6]
        require(items and len(items) % 2 == 1 and all(x == "," for x in items[1::2])
                and all(r.text_literal([x]) is not None for x in items[::2]))
    p.prefix_lines, p.scope, p.evidence = count, None, "verified-vector-gap"


def case_branches(w, pairs, op):
    """Support only a single discriminator with literal outcomes and a fallback."""
    args, named = r.arguments(w, op+1, pairs[op], pairs)
    require(not named and len(args) >= 3 and args[-1][:2] == ("TRUE", "~")
            and r.text_literal(args[-1][2:]) is not None)
    for a in args[:-1]:
        require(len(a) == 5 and r.field_name(a[:1]) and a[0] == args[0][0] and a[1] == "==" and a[3] == "~"
                and r.text_literal(a[2:3]) is not None and r.text_literal(a[4:]) is not None)
    return args[0][0], args[-1]


def caller(method, prefix, body):
    """Return validated caller identity and invariant fields for each side."""
    if method == "r-forwarded-fields":
        tokens = list(r.lex(body))
        missing, _, _ = delimiters(tokens)
        require(len(missing) == 1)
        source = prefix+body[:tokens[missing[0]].end]
    else:
        source = prefix+body
    ts, pairs = r.tokenize(source)
    w = [t.text for t in ts]
    if method == "r-arguments":
        require(r.field_name(w[:1]) and w[1:6] == ["<-", "dplyr", "::", "case_when", "("]
                and ts[5].start < len(prefix) and pairs[5] == len(w)-2 and w[-1] == w[0])
        return source, "verified-case-branches", case_branches(w, pairs, 5)
    if method == "r-forwarded-fields":
        require(w[:4] == ["insight", "::", "get_parameters", "("] and pairs[3] == len(w)-1
                and ts[3].start < len(prefix))
        args, fields = r.arguments(w, 4, pairs[3], pairs)
        require(len(args) == 1 and r.field_name(args[0]) and fields
                and all(v == (k,) and r.field_name(v) for k, v in fields.items()))
        return source, "verified-forwarding", args
    require(method == "r-test-arguments" and w[:3] == ["expect_snapshot", "(", "{"]
            and pairs[1] == len(w)-1 and pairs[2] == len(w)-2)
    op = next((k for k, end in pairs.items() if end == len(w)-3), None)
    require(op and op >= 8 and ts[op].start < len(prefix) and w[op-4] == "<-"
            and w[op-2] in ("::", ":::") and r.field_name(w[op-3:op-2]) and r.field_name(w[op-1:op]))
    args, fields = r.arguments(w, op+1, pairs[op], pairs)
    control = fields.pop("control", ())
    require(r.field_name(control) or (control[1:] == ("(", ")") and r.field_name(control[:1])))
    return source, "verified-snapshot-control", (args, fields)


def verify_caller(p, prefix, n, extract):
    h = p.hunk
    if p.matches or p.before or p.after:
        return False
    x, y = (caller(p.method, prefix, body) for body in (h.old, h.new))
    require(x[1:] == y[1:])
    # New enclosing context must not introduce a rule fact at an edited line.
    for src, start in ((x[0], h.old_start), (y[0], h.new_start)):
        require(all(f.end < start for f in extract(src, start-n)))
    p.prefix_lines, p.scope, p.evidence = n, None, x[1]
    return True
