"""Bounded patch-only evidence for simple edits inside cropped R argument lists.

Compare visible changes, never impute a caller or fill a hole with source.
No rule fact or match may be dropped. Keep a separate QC check on each
inference, even when the edit itself no longer needs a generic scope prompt.
"""
from . import r_rules as r
from .r_edges import require
from .r_evidence import case_branches


def words(source):
    return [t.text for t in r.lex(source)]


def changes(h):
    """Tokenize in context so comments and string contents cannot act as code."""
    def edited(body, start, lines):
        pos, line = 0, start
        for t in r.lex(body):
            line += body.count("\n", pos, t.start)
            pos = t.start
            if line in lines:
                yield t.text
    return list(edited(h.old, h.old_start, h.removed)), list(edited(h.new, h.new_start, h.added))


def branches(body):
    ts, pairs = r.tokenize("("+body)
    w = [t.text for t in ts]
    require(pairs.get(0) == len(w)-2 and r.field_name(w[-1:]))
    case_branches(w, pairs, 0)
    rows, _ = r.arguments(w, 1, pairs[0], pairs)
    require(len({a[2] for a in rows[:-1]}) == len(rows)-1)
    return rows


def mapping(h, deltas):
    """A single new literal mapping, with separate consumers of both literals."""
    require(not h.removed and len(h.added) == 1)
    old, new = branches(h.old), branches(h.new)
    require(new[:-2] + new[-1:] == old)
    key, value = new[-2][2], new[-2][4]
    require(key != value and all(a[4] != value for a in old[:-1]) and old[-1][2] != value)
    peers = []
    for token in (key, value):
        hits = [i for i, (a, b) in enumerate(deltas)
                if token not in a and any(b[j:j+2] == ["==", token] and r.field_name(b[j-1:j])
                                          for j in range(1, len(b)-1))]
        # Exclude the new mapping itself, which also uses an equality test.
        hits = [i for i in hits if "~" not in deltas[i][1]]
        require(len(hits) == 1)
        peers.extend(hits)
    require(len(set(peers)) == 2)
    return "patch-literal-mapping", peers


def forwarding(h, deltas):
    """One forwarded option already visible outside, repeated in qualified calls."""
    x, y = words(h.old), words(h.new)
    a, b = x.index(")"), y.index(")")
    require(x[a:] == y[b:] and b == a+4 and x[:a] == y[:a])
    name = y[b-1]
    extra = [",", name, "=", name]
    require(y[a:b] == extra and name not in x[:a]
            and any(x[j:j+4] == extra for j in range(a, len(x)-3)))
    peers, callees = [], set()
    for i, (u, v) in enumerate(deltas):
        if (u[1:2] == ["<-"] and r.field_name(u[:1]) and r.field_name(u[2:3])
                and u[3:4] == ["::"] and r.field_name(u[4:5]) and u[5:7] == ["(", x[0]]
                and u[-1] == ")" and v == u[:-1]+extra+[")"] and name not in u):
            ts, pairs = r.tokenize(" ".join(u))
            require(pairs.get(5) == len(ts)-1)
            args, fields = r.arguments(u, 6, len(u)-1, pairs)
            require(args == [(x[0],)] and all(val == (k,) for k, val in fields.items()))
            peers.append(i)
            callees.add(tuple(u[2:5]))
    require(len(peers) >= 2 and callees == {("insight", "::", "get_parameters")})
    return "patch-forwarding", peers


def insertion(old, new):
    """All possible suffix lengths for a single insertion, in linear time."""
    require(len(new) == len(old)+1)
    prefix = suffix = 0
    while prefix < len(old) and old[prefix] == new[prefix]:
        prefix += 1
    while suffix < len(old) and old[-1-suffix] == new[-1-suffix]:
        suffix += 1
    return range(len(old)-prefix, suffix+1)


def vectors(i, parts):
    """Allow repeated labels only when both tails determine one shared offset."""
    require(i > 0 and parts[i-1].method == "r-text-vectors")
    left, right = parts[i-1].hunk, parts[i].hunk
    gap = right.old_start-left.old_start-left.old.count("\n")-1
    require(0 < gap <= 12 and gap == right.new_start-left.new_start-left.new.count("\n")-1)

    def tails(a, b):
        u, v = words(a), words(b)
        end = u.index(")")
        # The first hunk's vector grammar has already checked both literal lists.
        require(v[-6:] == [")", ",", "stringsAsFactors", "=", "FALSE", ")"])
        items = v[:-6]
        require(len(items) >= 5 and len(items) % 2 == 1 and all(t == "," for t in items[1::2])
                and all(r.text_literal([t]) is not None for t in items[::2]))
        return u[:end:2], u[end:], items[::2]

    x, first, a = tails(left.old, right.old)
    y, second, b = tails(left.new, right.new)
    require(first == second)
    common = set(insertion(x, y)).intersection(insertion(a, b))
    require(len(common) == 1 and 0 < next(iter(common)) < min(len(x), len(a)))
    return "patch-aligned-vectors", [i-1]


def test_fields(body):
    # Both boundaries were already validated by the test recovery grammar.
    w = words(body)
    require(w.count("control") == 1)
    end = w.index("control")
    require(end > 0 and w[end-1:end+2] == [",", "control", "="])
    ts, pairs = r.tokenize("(" + " ".join(w[:end-1]) + ")")
    args, fields = r.arguments([t.text for t in ts], 1, len(ts)-1, pairs)
    require(not args and len(fields) >= 2)
    return tuple(fields)


def controls(i, parts, deltas):
    """Two uses of a control and one corresponding visible factory edit."""
    u, v = deltas[i]
    require(len(u) == 3 and u[:2] == v[:2] == ["control", "="] and r.field_name(u[2:])
            and len(v) == 5 and v[2].startswith("control_") and r.field_name(v[2:3])
            and v[3:] == ["(", ")"])
    require(all(a != u or b == v or b[:3] == v[:3] for a, b in deltas))
    fields = test_fields(parts[i].hunk.old)
    require(fields == test_fields(parts[i].hunk.new))
    assignments = [j for j, (a, b) in enumerate(deltas)
                   if a[:2] == [u[2], "<-"] or b[:2] == [u[2], "<-"]]
    require(len(assignments) == 1 and assignments[0] < i)
    k = assignments[0]
    a, b = deltas[k]
    require(a == [u[2], "<-"] + v[2:] and len(b) == 8 and b[:4] == a[:-1]
            and r.field_name(b[4:5]) and b[5] == "=" and b[6] in ("TRUE", "FALSE") and b[7] == ")")
    peers = [j for j, (x, y) in enumerate(deltas[:i]) if x == u and y == u[:2]+b[2:]
             and parts[j].method == "r-test-block"
             and test_fields(parts[j].hunk.old) == test_fields(parts[j].hunk.new) == fields]
    require(len(peers) == 1)
    return "patch-test-control", [k, peers[0]]


def corroborate(parts):
    """Consider only fully parsed, ordered hunks in one bounded file patch."""
    if len(parts) > 32 or sum(len(p.hunk.old)+len(p.hunk.new) for p in parts) > 96000:
        return
    sites = [(i, p) for i, p in enumerate(parts)
             if p.scope and not (p.evidence or p.matches or p.before or p.after)
             and p.method in ("r-arguments", "r-forwarded-fields", "r-test-arguments")]
    if not sites:
        return
    for a, b in zip(parts, parts[1:]):
        gap = b.hunk.old_start-a.hunk.old_start-a.hunk.old.count("\n")-1
        if gap < 0 or gap != b.hunk.new_start-a.hunk.new_start-a.hunk.new.count("\n")-1:
            return
    try:
        deltas = [changes(p.hunk) for p in parts]
    except SyntaxError:
        return
    for i, p in sites:
        try:
            if p.method == "r-forwarded-fields":
                label, peers = forwarding(p.hunk, deltas)
            elif p.method == "r-test-arguments":
                label, peers = controls(i, parts, deltas)
            elif i and parts[i-1].method == "r-text-vectors":
                label, peers = vectors(i, parts)
            else:
                label, peers = mapping(p.hunk, deltas)
            require(i not in peers and all(not parts[j].scope and not parts[j].matches for j in peers))
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            continue
        p.evidence, p.peer_hunks = label, tuple(sorted(peers))
        p.scope = None
