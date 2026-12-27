"""Describe bounded edits in cropped argument lists without naming the caller.

Only edits with no emitted rule facts qualify. Specific manual checks replace
the generic scope question. A caller is never inferred from the edit alone.
"""
from . import r_cuts, r_linked, r_options, r_rules as r, r_structural
from .r_edges import delimiters, require
from .r_peers import changes, words

CHECKS = {
    **r_cuts.TASKS,
    **r_linked.CHECKS,
    **r_structural.CHECKS,
    **r_options.CHECKS,
    "warning-handler-transfer": "Trace both warning handlers and check which additional calls can now skip tests.",
    "literal-name": "Check the added literal name against the complete registry and its consumer.",
    "widget-style": "Check that the enclosing widget loads the stylesheet alongside its script.",
    "dots-forwarding": "Check which arguments the ellipsis forwards, including defaults and overrides.",
    "option-forwarding": "Verify the new option, numeric default and validation at the receiving call.",
    "argument-rename": "Check old and new parameter names at each wrapper and receiving call.",
    "object-validator": "Check which type, name and duplicate checks remain after moving validation.",
}


def fields(body):
    ts = list(r.lex(body))
    missing, _, matched = delimiters(ts)
    require(missing and ts[missing[0]].text == ")")
    end = missing[0]
    w = [t.text for t in ts]
    args, named = r.arguments(w, 0, end, {i: j for j, i in matched.items()})
    return args, named, w[end+1:]


def registry(x, y):
    """Append one distinct identifier to a literal-only nested list."""
    require(len(x) >= 4 and len(y) == len(x)+1 and y[:-1] == x)
    names = [r.text_literal(a) for a in y]
    require(all(name and r.field_name([name]) for name in names) and len(set(names)) == len(names))


def stylesheet(u, v):
    require(list(u) in (["version", "package", "src", "script"],
                        ["version", "package", "src", "style", "script"]))
    key = "stylesheet" if "style" in u else "style"
    require(list(v) == ["version", "package", "src", key, "script"])
    base = r.text_literal(u["src"])
    package = r.text_literal(u["package"])
    require(base and package and u["version"] == ("utils", "::", "packageVersion", "(", *u["package"], ")"))
    require(r.text_literal(u["script"]) == base+".js" and r.text_literal(v[key]) == base+".css")
    require(all(u[k] == v[k] for k in ("version", "package", "src", "script")))
    require("style" not in u or u["style"] == v[key])


def validator(args, u, v):
    """Identify a validation move without asserting the checks are equivalent."""
    require(len(args) == 1 and list(u) == ["parent", "constructor", "validator"]
            and list(v) == ["parent", "constructor"] and v["parent"] == u["parent"])
    name = r.text_literal(args[0])
    old, new, check = u["constructor"], v["constructor"], u["validator"]
    require(name and check[:6] == ("function", "(", "self", ")", "{", "if")
            and {"return", "duplicated", "names"} <= set(check))
    tail = ("S7", "::", "new_object", "(", name, ")", "}")
    require(old[:4] == ("function", "(", name, "=") and old[-7:] == tail
            and new == old[:-7]+("check_named", "(", name, ",", "I", "(", *args[0], ")", ")")+tail)


def option(u, v, i, parts):
    require(i >= 2 and len(v) == len(u)+1 and len(u) >= 3 and list(v.items())[:-1] == list(u.items())
            and all(val == (k,) for k, val in v.items()))
    name = next(reversed(v))
    decl, validation = parts[i-2:i]
    require(decl.method == "r-formals" and not (decl.matches or validation.matches))
    a, b = words(decl.hunk.old), words(decl.hunk.new)
    require(name not in a and a[-2:] == [")", "{"] and b[:-6] == a[:-2]
            and b[-6:-3] == [",", name, "="] and r.number(b[-3]) is not None and b[-2:] == a[-2:])
    removed, added = changes(validation.hunk)
    require(not removed and len(added) == 4 and added[0].startswith("check_")
            and added[1:] == ["(", name, ")"])
    return i-2, i-1


def rename(i, parts, deltas):
    """A deprecated alias is removed and the replacement is forwarded."""
    old, new = deltas[i]
    require(len(old) == len(new) == 4 and old[1::2] == new[1::2] == ["=", ","])
    if old[0] != new[0]:
        source, target = old[0], new[0]
        require(old[2] == new[2] == target)
    else:
        source, target = old[2], new[2]
        require(old[0] == source and source != target)
    require(r.field_name([source]) and r.field_name([target]))
    # Both spelling changes must occur more than once alongside the
    # deprecation removal and a formal replacement in the same file.
    calls = [([source, "=", target, ","], [target, "=", target, ","]),
             ([source, "=", source, ","], [source, "=", target, ","])]
    require(all(deltas.count(pair) >= 2 for pair in calls))
    removed, renamed = [], []
    for j, (before, after) in enumerate(deltas):
        if before in [x for x, _ in calls]:
            require((before, after) in calls)
        if "deprecated" in before and source in before and source not in after:
            k = before.index(source)
            if before[k:k+5] == [source, "=", "deprecated", "(", ")"] and "is_present" in before:
                removed.append(j)
        if before[:2] == [source, ","] and before.count(source) >= 3 and target not in before:
            if [target if token == source else token for token in before] == after:
                renamed.append(j)
    require(len(renamed) == 1 and len(removed) >= 2 and max(removed) < renamed[0])
    require(not parts[renamed[0]].matches and all(not parts[j].matches for j in removed))
    return tuple(removed + renamed)


def classify(p, i, parts, deltas):
    x, u, end = fields(p.hunk.old)
    y, v, tail = fields(p.hunk.new)
    require(end == tail)
    if not u and not v and end == [")"]:
        registry(x, y)
        return "literal-name", ()
    if not x and not y and end == ["}"]:
        stylesheet(u, v)
        return "widget-style", ()
    if end[:3] == ["}", "else", "{"] and end[-1:] == ["("]:
        require(len(x) == 1 and r.field_name(x[0]) and y == x+[("...",)] and len(u) >= 3
                and list(u.items()) == list(v.items()) and all(val == (k,) for k, val in u.items()))
        a, b = words(p.hunk.old), words(p.hunk.new)
        require(b[:len(a)-len(end)-1] == a[:-len(end)-1] and b[-len(end)-3:-len(end)-1] == [",", "..."])
        return "dots-forwarding", ()
    require(x == y)
    if not end:
        validator(x, u, v)
        return "object-validator", ()
    if not x and end[:2] == ["class", "("] and end[4:7] == ["<-", "c", "("]:
        return "option-forwarding", option(u, v, i, parts)
    require(len(u) >= 3 and len(v) == len(u))
    return "argument-rename", rename(i, parts, deltas)


def resolve(parts):
    """Keep rule, context and coverage observations when evidence is incomplete."""
    sites = [(i, p) for i, p in enumerate(parts) if p.method == "r-arguments" and p.scope
             and not (p.before or p.after or p.matches or p.evidence)]
    if not sites or len(parts) > 32 or sum(len(p.hunk.old)+len(p.hunk.new) for p in parts) > 96000:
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
            kind, peers = classify(p, i, parts, deltas)
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            continue
        p.scope, p.evidence, p.peer_hunks = None, kind, peers
