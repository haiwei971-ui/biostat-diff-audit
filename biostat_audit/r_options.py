"""Convert bounded edits with a recognizable purpose into specific manual QC.

Keep the caller explicitly unverified. An unidentified edit, an unresolved
rule match or a change in an additional expression keeps the scope request.
"""
import re

from . import r_cuts, r_rules as r
from .r_edges import require
from .r_peers import changes, words

CHECKS = {
    "display-value": "Check that the diagnostic renders the same values and quotes the intended names.",
    "diagnostic-call": "Follow the diagnostic caller and confirm that the error still points to the right function.",
    "literal-registry": "Check the appended names for collisions in the full registration list.",
    "reference-metadata": "Verify that removing the identifier still leaves an unambiguous reference.",
    "edge-split": "Check every intermediate node and both directions of each expected dependency.",
    "argument-forwarding": "Trace the changed argument through its declaration, defaults and receiving calls.",
    "member-access": "Check that the selected member exists and returns the expected value in every instance.",
    "callback-list": "Verify callback declarations, their execution order and whether any are now optional.",
    "method-interface": "Check the changed method interface, forwarded validation options and all callers.",
    "qualified-expression": "Verify the binding and return type of the newly qualified expression.",
    "injected-call": "Resolve the injected functions and verify the selection predicate on boundary cases.",
    "layer-stat": "Confirm the statistic used to draw the interval and its handling of missing values.",
    "model-option": "Compare the full registration, supported submodels and effective model defaults.",
    "prediction-transform": "Check the prediction scale, postprocessing, probability vector and interval coverage.",
    "parameter-tags": "Verify which parameters are available at training and prediction time.",
    "model-controls": "Check the removed model option and its effective default in both test paths.",
    "fitted-output": "Trace the fitted series, time index and parameter vector to their previous definitions.",
    "baseline-vector": "Confirm the baseline timepoints and visits against the analysis specification.",
}


def literal(values):
    return len(values) == 1 and r.text_literal(values) is not None


def difference(old, new):
    """Strip the equal prefix and suffix without moving duplicate occurrences."""
    i = 0
    while i < min(len(old), len(new)) and old[i] == new[i]:
        i += 1
    j = 0
    while j < min(len(old), len(new))-i and old[-1-j] == new[-1-j]:
        j += 1
    return old[i:len(old)-j], new[i:len(new)-j]


def vectors(x, y, tail, heading):
    if (tail == [")"] and re.fullmatch(r"(?:utils::)?globalVariables\(\s*c\(", heading)
            and len(y) > len(x) >= 3 and y[:len(x)] == x):
        names = [r.text_literal(v) for v in y]
        require(all(v and r.field_name([v]) for v in names) and len(set(names)) == len(names))
        return "literal-registry"
    require(len(x) >= 4 and len(x) % 2 == 0 and len(y) > len(x) and len(y) % 2 == 0
            and all(literal(t) for t in x+y) and "arrange" in tail and "expect_equal" in tail)
    old, new = ([(v[0], w[0]) for v, w in zip(seq[::2], seq[1::2])] for seq in (x, y))
    require(len(set(new)) == len(new) and len(set(old)) == len(old))
    added = set(new) - set(old)
    for source, target in set(old) - set(new):
        path = [mid for a, mid in added if a == source and (mid, target) in added]
        require(len(path) == 1 and path[0] not in {v[0] for v in x})
        added.difference_update({(source, path[0]), (path[0], target)})
    require(not added)
    return "edge-split"


def declaration(i, parts, edits):
    """Require a separate declaration, validation or repeated receiver."""
    x, y = edits[i]
    if len(x) == 3 and x[1] == "," and y == x[:1] and r.field_name(x[:1]) and r.field_name(x[2:]):
        for j, (old, new) in enumerate(edits):
            if (j == i-1 and parts[j].method == "r-formals" and old[:len(new)] == new and
                    new[:2] == [x[0], "="] and old[len(new):] in
                    [[",", x[2], "=", flag] for flag in ("TRUE", "FALSE", "NULL")]):
                return "argument-forwarding", (j,)
    if bool(x) == bool(y):
        return None
    change = x or y
    name = change[0]
    if change == [name, "=", name, ","] and r.field_name([name]) and name not in r_cuts.DANGER:
        column = 0 if x else 1
        peers = []
        for j, item in enumerate(edits):
            declaration = parts[j].hunk
            if (j >= i or parts[j].matches or parts[j].method != "r-formals"
                    or not declaration.heading or declaration.heading != parts[i].hunk.heading):
                continue
            source, target = item[column], item[1-column]
            if (name not in target and
                    any(source[k:k+3] in [[name, "=", v] for v in ("NULL", "TRUE", "FALSE")]
                        for k in range(len(source)))):
                peers.append(j)
        if len(peers) == 1:
            return "argument-forwarding", tuple(peers)
        # Parallel dispatch branches must agree on the forwarding edit.
        def branch(h):
            w = words(h.new)
            return (w.count(name) == 2 and "..." in w and "else" in w and "if" in w
                    and sum(w[k-1] == "=" and w[k-2] == v for k,v in enumerate(w) if k > 1) >= 3)
        peers = [j for j,p in enumerate(parts) if j != i and edits[j] == (x,y)
                 and p.method == parts[i].method and not p.matches and branch(p.hunk)
                 and p.hunk.heading == parts[i].hunk.heading and p.hunk.heading]
        if len(peers) == 1 and y and branch(parts[i].hunk):
            return "argument-forwarding", tuple(peers)
    if name.startswith("on_") and change in ([name, ","], [name, "=", "NULL", ","]):
        siblings = [j for j,(old,new) in enumerate(edits) if j != i and not old and
                    (new in ([name, ","], [name, "=", "NULL", ","]) or
                     len(new) == 2 and r.text_literal(new[:1]) == name and new[1] == ",")]
        if len(siblings) == 2:
            return "callback-list", tuple(siblings)
    if x == [name, "=", "NULL", ","] and r.field_name([name]):
        methods = [j for j,p in enumerate(parts) if p.method == "r-class-members" and
                   any(edits[j][1][k:k+3] == [name, "=", "function"] for k in range(len(edits[j][1])))]
        if len(methods) == 1:
            return "method-interface", tuple(methods)
    return None


def injected(x, y):
    """Every token except braces around named callees must be unchanged."""
    names, plain = [], []
    i = 0
    while i < len(y):
        if y[i:i+2] == ["{", "{"]:
            require(y[i+3:i+6] == ["}", "}", "("] and r.field_name(y[i+2:i+3]))
            names.append(y[i+2])
            plain.append(y[i+2])
            i += 5
        else:
            plain.append(y[i])
            i += 1
    require(plain == x and names and not set(names) & r_cuts.DANGER)


def method_edit(x, y):
    """Validate a change inside an R6 member. Reject unrelated extra statements."""
    if x[1:4] == y[1:4] == ["=", "function", "("] and x[0] == y[0]:
        def interface(w):
            require(w[-1] == "," and "self" in w and "$" in w and w.count("function") == 1)
            tokens, pairs = r.tokenize(" ".join(w[:-1]))
            require([t.text for t in tokens] == w[:-1])
            args, fields = r.arguments(w, 4, pairs[3], pairs)
            return args, fields, w[pairs[3]+1:-1]
        a, u, left = interface(x)
        b, v, right = interface(y)
        require(a == b and u.items() < v.items())
        for label in v.keys()-u.keys():
            require(label not in r_cuts.DANGER and (literal(v[label]) or v[label] in (("TRUE",), ("FALSE",))))
            idx = right.index(label)
            require(right[idx-1:idx+3] == [",", label, "=", label])
            del right[idx-1:idx+3]
        require(left == right)
        return "method-interface"
    if "private" in x:
        # Field access becomes a zero-argument method on the same receiver.
        normalized = list(y)
        for j in range(len(y)-3, 1, -1):
            if y[j-2:j] == ["private", "$"] and y[j+1:j+3] == ["(", ")"]:
                del normalized[j+1:j+3]
        require(normalized == x and x != y)
    else:
        require(x[:2] == y[:2] == ["print", "("] and x[3:6] == ["(", "self", ","]
                and y[2:6] == ["self", "$", x[2], "("] and literal(x[6:7]) and literal(y[6:7])
                and x[7:] == [")", ")"] and y[7:11] == [")", ")", "private", "$"]
                and len(y) == 14 and r.field_name(y[11:12]) and y[-2:] == ["(", ")"])
    return "member-access"


def classify(i, parts, edits, fields):
    p = parts[i]
    h = p.hunk
    x, y = edits[i]
    a, b = words(h.old), words(h.new)
    siblings = tuple(j for j, item in enumerate(edits) if j != i and item == (x,y))
    require(x != y and len(a)+len(b) <= 2048)
    if p.before or p.after:
        require(not p.matches and len(p.before) == len(p.after) == 1 and
                p.before[0].rule == p.after[0].rule == "BSA-03" and
                p.before[0].value == p.after[0].value and p.before[0].key == p.after[0].key and
                p.before[0].start > max(h.removed) and p.after[0].start > max(h.added))
        u, left, tail = fields(h.old)
        v, right, end = fields(h.new)
        require(tail == end and not left and not right)
        return vectors(u, v, tail, h.heading), ()
    require(not (set(x+y) & (r_cuts.DANGER - {"conf.level"})))
    peer = declaration(i, parts, edits)
    if peer:
        return peer
    if x[:2] == ["enumerate", "("] and x[3:] == [",", "quote_fun", "=", "squote", ")"]:
        require(r.field_name(x[2:3]) and r.text_literal(y) == "{.val {"+x[2]+"}}" and siblings)
        return "display-value", siblings
    if x[:3] == ["call", "=", "caller_env"] and y == ["call", "=", "call"]:
        require(x[3:] in (["(", ")"], ["(", "1", ")"]) and r.text_literal(a[:1]) and
                a[:1] == b[:1] and a[1:2] == [","])
        return "diagnostic-call", ()
    if x[:7] == ["rlang", "::", "abort", "(", "glue", "::", "glue"]:
        require(x[7:] == ["(", *y[4:5], ")", ")"] and y[:4] == ["cli", "::", "cli_abort", "("]
                and y[5:] == [")"] and literal(y[4:5]))
        return "diagnostic-call", ()
    if "filter_join" in a and "{" in y and "}" in y and "%>%" in a:
        injected(a, b)
        return "injected-call", ()
    if not x and y[-1:] == [","] and y[1:2] == ["="] and y[3::2] in (["$", ","], ["$", "$", ","]):
        require(r.text_literal(y[:1]) == y[-2] or y[0] == "packages" and y[-2].endswith("packages"))
        require(all(r.field_name([v]) for v in y[2:-1:2]))
        return "member-access", ()
    if x[:2] == y[:2] and len(x) >= 3 and x[1] == "=" and x[3:4] == ["("] and siblings:
        if y[3:4] == ["::"] and x[2:] == y[4:] and r.field_name(y[2:3]) and "exprs" in a:
            return "qualified-expression", siblings
    if p.method == "r-member-fields" and "function" in a and "function" in b and ("function" in x or "private" in x or "print" in x) and "R6Class" in h.heading:
        return method_edit(x, y), ()
    if y[:2] == ["stat", "="] and a[-1] == b[-1] == "+" and {"ymin", "ymax", "na.rm"} <= set(a):
        require(len(y) == 4 and y[-1] == "," and (literal(y[2:3]) or r.field_name(y[2:3])))
        require(not x or x[:2] == y[:2] and len(x) == 4 and literal(x[2:3]) and x[-1] == ",")
        return "layer-stat", ()
    if x[:2] == y[:2] and x[1:3] == ["=", "p_int"] and "tags" in x:
        old, new = difference(x, y)
        require(not old and len(new) == 2 and "," in new and
                r.text_literal([v for v in new if v != ","]) and y.count("tags") == 1)
        return "parameter-tags", ()
    if x[:2] == ["post", "="] and x[2] == "NULL" and r.field_name(y[2:3]) and siblings:
        require(x[:2] == y[:2] and x[3:] and len(x) == len(y) and "args" in x)
        diff = [j for j in range(3,len(x)) if x[j] != y[j]]
        require(len(diff) == 1 and x[diff[0]-3:diff[0]] == ["::", "expr", "("] and
                r.field_name(x[diff[0]:diff[0]+1]) and r.field_name(y[diff[0]:diff[0]+1]))
        return "prediction-transform", siblings
    if x[:3] == y[:3] == ["func", "=", "c"]:
        require(x[:10] == y[:10] and x[8:10] == ["fun", "="] and
                literal(x[10:11]) and literal(y[10:11]) and x[11:] == [")", ",", "transform", "=", "TRUE", ","]
                and y[11:] == [")", ","])
        return "prediction-transform", ()
    if x[:2] == ["fitted", "="] and x[2:4] == ["ts", "("] and "par" in x:
        pos = x.index("par")
        require(y[:4] == x[:4] and y[5] == "$" and y[6:pos+4] == x[4:pos+2]
                and y[pos+4:pos+7] == ["c", "(", x[-1]] and y[-3] == "," and y[-1] == ")")
        for j, (old, new) in enumerate(edits):
            if not new and old == [x[-1], "<-", *y[pos+4:], x[4], "<-", *y[4:7]]:
                return "fitted-output", (j,)
    if x[1:4] == ["=", "list", "("] and x[0].endswith("_control") and siblings:
        u, v = difference(x,y)
        require(not v and len(u) == 4 and u[:1] == [","] and u[2] == "=" and
                r.field_name(u[1:2]) and r.number(u[3]) is not None)
        return "model-controls", siblings
    u, left, tail = fields(h.old)
    v, right, end = fields(h.new)
    require(tail == end)
    if not left and not right:
        return vectors(u, v, tail, h.heading), ()
    require(u == v)
    if list(left) == list(right)+["doi"] and right.items() < left.items():
        require("publisher" in left and "pages" in left and (r.text_literal(left["doi"]) or "").startswith("10."))
        return "reference-metadata", ()
    if {"range","inclusive","trans","label","finalize"} <= left.keys() and siblings:
        require(x[:2] == ["default","="] and not y and r.number(x[2]) is not None and len(x) == 4)
        return "model-option", siblings
    if {"parsnip","original","func","has_submodel"} <= left.keys():
        require(x == ["has_submodel","=","TRUE"] and y == ["has_submodel","=","FALSE"])
        return "model-option", ()
    require(left.items() < right.items() and right.keys()-left.keys() == {"baseline_timepoints"}
            and "baseline_visits" in left and {"tgt_var","ref_var"} <= left.keys())
    timepoints = right["baseline_timepoints"]
    require(timepoints[:2] == ("c","(") and timepoints[-1] == ")" and literal(timepoints[2:-1]))
    return "baseline-vector", ()


def resolve(parts, fields):
    sites = [(i,p) for i,p in enumerate(parts) if p.scope and not p.matches and not p.evidence
             and p.method in ("r-member-fields", "r-clipped-fields", "r-arguments")]
    if not sites or len(parts) > 32 or sum(len(p.hunk.old)+len(p.hunk.new) for p in parts) > 96000:
        return
    for left, right in zip(parts, parts[1:]):
        a, b = left.hunk, right.hunk
        delta = b.old_start-a.old_start-a.old.count("\n")
        if delta < 1 or delta != b.new_start-a.new_start-a.new.count("\n"):
            return
    try:
        edits = [changes(p.hunk) for p in parts]
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        return
    for i, p in sites:
        try:
            tag, peers = classify(i, parts, edits, fields)
        except (SyntaxError, KeyError, IndexError, ValueError, RecursionError, OverflowError):
            continue
        p.scope, p.evidence, p.peer_hunks = None, tag, peers
