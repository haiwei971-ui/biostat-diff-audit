"""Evidence for a named tolerance in a cropped test, without guessing a callee."""
from . import r_edges, r_rules as r
from .model import Fact


def field(source, first):
    if "tolerance" not in source:
        return None
    tokens = list(r.lex(source))
    missing, _, matched = r_edges.delimiters(tokens)
    w = [t.text for t in tokens]
    if not missing or w[missing[0]] != ")":
        return None
    end = missing[0]
    pairs = {start: stop for stop, start in matched.items()}
    args, named = r.arguments(w, 0, end, pairs)
    value = named.pop("tolerance", None)
    if value is None:
        return None
    i = 0
    while i < end:
        if (not i or w[i-1] == ",") and w[i:i+2] == ["tolerance", "="]:
            line = first + source.count("\n", 0, tokens[i].start)
            signature = (args, named) if len(args) >= 2 or {"object", "expected"} <= named.keys() else None
            return line, signature, value
        i = pairs.get(i, i) + 1
    return None


def compare(h, old, new):
    """Record the visible argument line. Leave the identity of the call open."""
    a = field(h.old, h.old_start)
    b = field(h.new, h.new_start)
    if (not a and not b) or (a and b and a[2] == b[2]):
        return None
    if a and b and a[1] and a[1] == b[1] and a[0] in h.removed and b[0] in h.added:
        for facts, (line, _, value) in ((old, a), (new, b)):
            level = r.number(value[0]) if len(value) == 1 else None
            facts.append(Fact("BSA-03", ("cropped-tolerance",), level, line, line))
    return ("Changed tolerance in a cropped test. Verify the enclosing call",
            b[0] if b else None, a[0] if a else None)
