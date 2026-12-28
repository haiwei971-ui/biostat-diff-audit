"""Convert bounded edits with a recognizable purpose into specific manual QC.

Keep the caller explicitly unverified. An unidentified edit, an unresolved
rule match or a change in an additional expression keeps the scope request.
"""
import re

from . import r_cuts, r_peer_tasks, r_rules as r
from .r_edges import require
from .r_peers import changes, words

CHECKS = {
    **r_peer_tasks.CHECKS,
    "sample-weights": "Check category order, weight length and normalization, replacement and seeded results in both branches.",
    "column-names": "Compare generated column names and confirm downstream selections still use the same columns.",
    "method-choice": "Check the additional method, selection default and reproducibility with the supplied seed.",
    "keyed-default": "Check default propagation and row and key alignment for the new field.",
    "display-scale": "Verify the conversion factor and units on both axes in the rendered output.",
    "removed-step": "Check the omitted checklist step and where its validation is performed now.",
    "session-forwarding": "Verify that the same Shiny session reaches the callback and concurrent sessions remain isolated.",
    "positional-tail": "Check that each appended positional argument maps to the intended formal in every call.",
    "field-access": "Check access through the replacement method and verify that the private field is initialized.",
    "plot-parameter": "Compare line widths, marker sizes, padding and alignment in both rendered outputs.",
    "printed-digits": "Check rounding at the display threshold and verify the underlying p-values are unchanged.",
    "parallel-stream": "Repeat the full call with fixed inputs and compare RNG streams across worker counts.",
    "flag-default": "Check the effective flag, including inherited defaults and any rebound T or F names.",
    "error-class": "Confirm the renamed condition class still reaches every intended handler and test.",
    "type-list": "Check the newly allowed input types, conversions and missing-value behavior at the receiver.",
    "callback-pair": "Check both callback slots, registration order, defaults and execution on failed evaluations.",
    "number-format": "Compare labels before and after numeric coercion, including units, missing values and precision.",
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


def sample_branch(x, y):
    """A literal weighted draw is kept as one branch of a new conditional."""
    if (x[1:4] != ["=", "c", "("] or x[-1:] != [","] or not r.field_name(x[:1])
            or not {"prob", "sample_fct"}.issubset(x) or len(y) != len(x)+32):
        return False
    categories, weights = y[6], y[12]
    if not all(r.field_name([t]) for t in (categories, weights)) or categories == weights:
        return False
    if (y[:16] != x[:2]+["if", "(", "is.null", "(", categories, ")", "&", "&",
                           "is.null", "(", weights, ")", ")", "{"]
            or y[16:16+len(x)-3] != x[2:-1]):
        return False
    tail = y[16+len(x)-3:]
    size = tail[7]
    if not r.field_name([size]) or tail != [
            "}", "else", "{", "sample", "(", categories, ",", size, ",", "prob", "=", weights,
            ",", "replace", "=", "TRUE", ")", "}", ","]:
        return False
    end = x.index(")")
    names = x[4:end]
    if x[end+1:end+9] not in [[op, "sample_fct", "(", size, ",", "prob", "=", "c"] for op in r.PIPES]:
        return False
    probs = x[end+10:-3]
    return (x[end+9] == "(" and x[-3:] == [")", ")", ","] and len(names) == len(probs) >= 3
            and len(names) % 2 and names[1::2] == probs[1::2] == [","]*(len(names)//2)
            and all(literal([n]) for n in names[::2]) and all(r.number(p) is not None for p in probs[::2]))


def linked_option(i, parts, edits):
    """Require separate supporting edits within this file, never a guessed caller."""
    x, y = edits[i]
    other = [(j, a, b) for j,(a,b) in enumerate(edits) if i != j and not parts[j].matches]
    if (len(x) == 4 and x[1] == "(" and x[-1] == ")" and y == x[:3]+[",", "shinysession", ")"]
            and r.field_name(x[:1]) and r.field_name(x[2:3]) and "session" in words(parts[i].hunk.old)):
        prefix = [x[0], "=", "function", "(", x[2]]
        peers = [j for j,a,b in other if a[:7] == prefix+[")", "{"]
                 and b[:9] == prefix+[",", "session", ")", "{"]]
        if len(peers) == 1:
            return "session-forwarding", tuple(peers)
    if (len(x) == 1 and 5 <= len(y) <= 17 and y[:1] == x and len(y) % 2
            and y[1::2] == [","]*(len(y)//2) and all(r.field_name([v]) for v in y[::2])
            and len(set(y[::2])) == len(y[::2])):
        def prefix(j):
            w = words(parts[j].hunk.new)
            return w[:w.index(")")] if ")" in w else []
        tail = prefix(i)
        peers = [j for j,a,b in other if parts[j].method == "r-formals" and a == x and b[:len(y)] == y
                 and len(tail) >= len(y)+4 and tail[-len(y):] == y and prefix(j) == tail]
        if len(peers) == 1:
            return "positional-tail", tuple(peers)
    if (x[1:] == ["=", "NULL", ","] and not y and r.field_name(x[:1])
            and "R6Class" in parts[i].hunk.heading):
        name, slot = x[0], "." + x[0]
        backing = [j for j,a,b in other if not a and b == [slot, "=", "NULL", ","]]
        method = [j for j,a,b in other if not a and b[:4] == [name, "=", "function", "("]
                  and any(b[k:k+3] == ["private", "$", slot] for k in range(len(b)))]
        if len(backing) == len(method) == 1:
            return "field-access", tuple(sorted(backing+method))


def local_option(x, y, heading, before, after):
    """Classify bounded option edits only. A named task still requires its caller."""
    if not x and y == [".options.future", "=", "list", "(", "seed", "=", "TRUE", ")", ","]:
        return "parallel-stream"
    if (x[:2] == y[:2] == ["datatable.old.matrix.autoname", "="] and len(x) == len(y) == 3
            and {x[2], y[2]} == {"TRUE", "FALSE"} and "options" in before
            and sum(t.startswith("datatable.") for t in before) >= 3):
        return "column-names"
    if not heading or len(x)+len(y) > 192:
        return None
    if sample_branch(x, y):
        return "sample-weights"
    if (not y and x[:2] == ["todo", "("] and x[3:] == [")", ","] and literal(x[2:3])
            and before.count("todo") >= 3 and before.count(x[2]) == 1):
        return "removed-step"
    if (not x and len(y) == 2 and literal(y[:1]) and y[1] == "," and after.count(y[0]) == 1
            and ")" in before):
        end = before.index(")")
        if (end >= 5 and end % 2 and before[end:end+4] == [")", ",", "seed", "="]
                and len(before) > end+4 and r.number(before[end+4]) is not None
                and all(t == "," for t in before[1:end:2]) and all(literal([t]) for t in before[:end:2])
                and y[0] in after[:end+2:2]):
            return "method-choice"
    if (not x and y and r.field_name(y[:1]) and y[1:] == ["=", "fpstruct", "(", "nrow", "=", "nrow",
            ",", "keys", "=", "keys", ",", "default", "=", y[0], ")", ","] and before.count("fpstruct") >= 2):
        return "keyed-default"
    if (len(x) == 13 and x[:2] == ["sprintf", "("] and x[2].startswith(('"', "'")) and x[3:6] == [",", "width", "*"]
            and x[7:10] == [",", "height", "*"] and x[6] == x[10] and r.number(x[6])
            and x[-2:] == [")", ","] and len(y) == 17 and r.number(y[8])
            and y == x[:7]+["*", y[8]]+x[7:11]+["*", y[8]]+x[11:]):
        return "display-scale"
    old, new = difference(x, y)
    if not x and len(y) == 4 and y[1] == "=" and y[-1] == ",":
        if y[0] == y[2] and r.field_name(y[:1]):
            def forwarded(seq):
                return {n for n, op, value in zip(seq, seq[1:], seq[2:])
                        if op == "=" and n == value and r.field_name([n])}
            prior = forwarded(before)
            if len(prior) >= 3 and forwarded(after) - prior == {y[0]}:
                return "argument-forwarding"
        if (y[0].startswith(("align_", "dot_", "point_")) and
                (y[2] in ("TRUE", "FALSE") or r.number(y[2]) is not None)):
            return "plot-parameter"
    if x[:2] == y[:2] and len(x) in (3, 4) and x[1] == "=" and x[3:] == y[3:] and len(x) == len(y):
        if x[0] == "class" and literal(old) and literal(new):
            return "error-class"
        if (x[0] in ("lock_envir", "verbose", "enforce_admins", "quiet")
                and {x[2], y[2]} <= {"TRUE", "FALSE", "T", "F", "NULL"}):
            return "flag-default"
    if ("pval.digits" in y and heading.rstrip().endswith("(")
            and ((x[:2] == y[:2] == ["pval.digits", "="] and len(x) == len(y) == 4
                  and x[-1] == y[-1] == "," and x[2].removesuffix("L").isdigit() and y[2].removesuffix("L").isdigit())
                 or (y[:-4] == x and y[-4:-2] == ["pval.digits", "="] and
                     y[-2].removesuffix("L").isdigit() and y[-1] == ","))):
        return "printed-digits"
    if (old == ["size"] and new == ["linewidth"] and "=" in x and
            any(t in x for t in ("element_line", "tip.length", "size.minor"))):
        return "plot-parameter"
    if not old and new == ["linewidth", "=", "NULL", ","] and "linetype" in x and "size" in x:
        return "plot-parameter"
    if (x == ["point.padding", "=", "to_unit", "(", "0", ")", ","] and
            y == x[:4]+["sqrt", "(", ".Machine", "$", "double.eps", ")"]+x[5:]):
        return "plot-parameter"
    if (x[:4] == y[:4] == ["feature_types", "=", "c", "("] and
            x[-2:] == y[-2:] == [")", ","]):
        groups = []
        for seq in (x[4:-2], y[4:-2]):
            require(len(seq) % 2 and all(t == "," for t in seq[1::2]))
            names = [r.text_literal([v]) for v in seq[::2]]
            require(all(names) and len(set(names)) == len(names))
            groups.append(set(names))
        if groups[0] < groups[1]:
            return "type-list"
    if not x and len(y) in (4, 8) and y[0].startswith("on_") and "_before_" in y[0]:
        end = len(y)//2
        if (y[end] == y[0].replace("_before_", "_after_") and
                y[1:end] == y[end+1:] and y[1:end] in ([","], ["=", "NULL", ","])):
            return "callback-pair"
    if (x and len(x) % 12 == 0 and len(y) == len(x)//12*15 and
            all(x[i:i+6] == ["transform", "=", "function", "(", "x", ")"] and
                x[i+7] == "$" and x[i+8].startswith("pretty_") and x[i+9:i+12] == ["(", "x", ")"] and
                y[j:j+15] == x[i:i+10]+["as.numeric", "(", "x", ")", ")"]
                for i, j in zip(range(0,len(x),12),range(0,len(y),15)))):
        return "number-format"
    if (heading.startswith("globalVariables(") and len(y) > len(x) and y[:len(x)] == x
            and len(y) % 2 and all(v == "," for v in y[1::2])
            and all(r.field_name([r.text_literal([v]) or ""]) for v in y[::2])
            and len(set(y[::2])) == len(y[::2])):
        return "literal-registry"
    return None


def classify(i, parts, edits, fields):
    p = parts[i]
    h = p.hunk
    x, y = edits[i]
    a, b = words(h.old), words(h.new)
    siblings = tuple(j for j, item in enumerate(edits) if j != i and item == (x,y))
    require(x != y and len(a)+len(b) <= 2048)
    if not (p.before or p.after or p.matches):
        if not set(x+y) & r_cuts.DANGER:
            linked = linked_option(i, parts, edits)
            if linked:
                return linked
        task = local_option(x, y, h.heading, a, b)
        if task == "argument-forwarding":
            # Only a unique new empty default can corroborate a call. A
            # second use or a computed default still needs scope review.
            peers = [j for j, (u, v) in enumerate(edits) if j != i and (y[0] in u or y[0] in v)]
            if len(peers) == 1 and peers[0] < i:
                removed, added = difference(*edits[peers[0]])
                if not removed and added in ([y[0], "=", "NULL", ","],
                                             [y[0], "=", "character", "(", ")", ","]):
                    return task, tuple(peers)
            task = None
        if task:
            return task, ()
    if p.before or p.after:
        require(not p.matches and len(p.before) == len(p.after) == 1 and
                p.before[0].rule == p.after[0].rule == "BSA-03" and
                p.before[0].value == p.after[0].value and p.before[0].key == p.after[0].key and
                p.before[0].start > max(h.removed) and p.after[0].start > max(h.added))
        u, left, tail = fields(h.old)
        v, right, end = fields(h.new)
        require(tail == end and not left and not right)
        return vectors(u, v, tail, h.heading), ()
    # Summary names can also be argument labels or quoted variables.
    # Limit the exceptions to these two grammars. A real call, ambiguous
    # token or extra edit must keep its own evidence or generic prompt.
    risky = set(x+y) & (r_cuts.DANGER - {"conf.level"})
    if "filter_join" in a and "{" in y and "}" in y and "%>%" in a:
        if all(w[j+1:j+2] == ["="] for w in (a, b) for j, t in enumerate(w) if t == "var"):
            risky.discard("var")
        require(not risky)
        injected(a, b)
        return "injected-call", ()
    if x[:3] == ["post", "=", "NULL"] and siblings:
        if all(w[j-3:j] == ["::", "expr", "("] and w[j+1:j+2] == [")"]
               for w in (a, b) for j, t in enumerate(w) if t == "quantile"):
            risky.discard("quantile")
    require(not risky)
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
             and p.method in ("r-member-fields", "r-clipped-fields", "r-arguments", "r-function-split")]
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
        linked = None
        if not (p.before or p.after) and len(parts) > 1:
            try:
                linked = r_peer_tasks.match(i, parts, edits)
            except (SyntaxError, KeyError, IndexError, ValueError, RecursionError, OverflowError):
                pass
        if linked:
            # Preserve both original scope coordinates, even when these are
            # the function edges instead of the first changed lines.
            p.handler_lines = (p.scope[2], p.scope[1])
            p.evidence, p.peer_hunks = linked
            p.scope = None
            continue
        if p.method == "r-function-split":
            continue
        try:
            tag, peers = classify(i, parts, edits, fields)
        except (SyntaxError, KeyError, IndexError, ValueError, RecursionError, OverflowError):
            continue
        p.scope, p.evidence, p.peer_hunks = None, tag, peers
