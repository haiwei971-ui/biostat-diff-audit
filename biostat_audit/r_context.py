"""Corroborate cropped R edits with other parsed hunks of the same file.

Only visible tokens and existing rule facts participate. Leave the local
matches and scope requests in place whenever the evidence is incomplete.
"""
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import r_edges, r_rules as r
from .model import Fact
from .patch import Hunk


SURVIVAL = {"BSA-17", "BSA-18", "BSA-19"}


@dataclass
class Analysis:
    hunk: Hunk
    before: list[Fact]
    after: list[Fact]
    matches: list[tuple]
    method: str | None = None
    scope: tuple | None = None
    evidence: str | None = None
    moves: list = field(default_factory=list)
    candidates: dict | None = None
    prefix_lines: int = 0
    evidence_lines: tuple | None = None
    peer_hunks: tuple = ()
    guard_candidates: tuple = ()
    guard_line: int | None = None
    handler_lines: tuple | None = None


def assignment(line, model):
    """Read the target of a complete model assignment with known wrappers."""
    tokens, pairs = r.tokenize(line)
    w = [t.text for t in tokens]
    if len(w) < 5 or w[1] != "<-" or not r.field_name(w[:1]):
        return None
    i, end = 2, len(w) - 1
    while w[i] in ("summary", "suppressWarnings") and pairs.get(i+1) == end:
        i, end = i+2, end-1
    if w[i:i+2] == ["survival", "::"]:
        i += 2
    if w[i:i+2] == [model, "("] and pairs.get(i+1) == end:
        return w[0]
    return None


def unpaired(part, model, side):
    """Find unambiguous local observations from this specific model call."""
    _, name, target = model.key
    keys = {model.key, ("time", (name, target)), ("event", (name, target))}
    if name == "coxph":
        keys.add(("coxph_options", target))
    elif name == "survdiff":
        keys.add(("survdiff_options", target))
    found = {}
    for i, pair in enumerate(part.matches):
        fact = pair[side]
        if fact and fact.start == model.start and fact.key in keys:
            if pair[1-side] or pair[2] or fact.key in found or fact.value is None:
                return {}
            found[fact.key] = (i, fact)
    return found


def pair_models(parts):
    """Require one model of this kind on each side, including untouched calls."""
    models = defaultdict(lambda: ([], []))
    for part in parts:
        for side, facts in enumerate((part.before, part.after)):
            for f in facts:
                if f.rule == "BSA-19" and f.key[0] == "model":
                    models[f.key[1]][side].append((part, f))
    for name, (left, right) in models.items():
        if len(left) != 1 or len(right) != 1:
            continue
        (a, old), (b, new) = left[0], right[0]
        if (a is b or a.method != "r-function-split" or b.method != a.method
                or old.start <= a.scope[2] or new.start <= b.scope[1]
                or old.key != new.key or old.start != old.end or new.start != new.end
                or old.start not in a.hunk.removed or new.start not in b.hunk.added):
            continue
        try:
            target = assignment(a.hunk.old.split("\n")[old.start-a.hunk.old_start], name)
            if not target or target != assignment(b.hunk.new.split("\n")[new.start-b.hunk.new_start], name):
                continue
        except SyntaxError:
            continue
        prior, current = unpaired(a, old, 0), unpaired(b, new, 1)
        if old.key not in prior or prior.keys() != current.keys():
            continue
        # Retain the new-side observation order. The normal comparison will
        # cancel identical values and report changes at both original lines.
        removed = set()
        for key, (i, before) in prior.items():
            j, after = current[key]
            b.matches[j] = (before, after, False)
            removed.add(i)
        a.matches = [pair for i, pair in enumerate(a.matches) if i not in removed]
        a.evidence = b.evidence = "paired-model-assignment"


LEVEL = re.compile(r"(?:conf(?:idence)?[._]?(?:int|level)|ci[._]?level)", re.I)


def reporting_edit(part, name, level):
    """A single new argument or a single replacement of a percentage label."""
    h = part.hunk
    if len(h.added) != 1 or part.matches:
        return None
    pos = min(h.added) - h.new_start
    w = [t.text for t in r.lex(h.new.split("\n")[pos])]
    if not h.removed and w == [name, "=", name, ","]:
        return "forward"
    if len(h.removed) != 1 or min(h.removed)-h.old_start != pos:
        return None
    old = h.old.split("\n")[pos]
    label = r.text_literal([t.text for t in r.lex(old)])
    if not label or w[:2] != ["paste0", "("] or w[-1:] != [")"]:
        return None
    if w[2:-2] not in ([name, "*", "100", ","], ["(", name, ")", "*", "100", ","]):
        return None
    suffix = r.text_literal(w[-2:-1])
    # Compare the whole label, preserving the percent sign, spacing and units.
    percent = format(level * 100, "f").rstrip("0").rstrip(".")
    if suffix and suffix.startswith("%") and label == percent + suffix:
        return "label"
    return None


# summary.coxph's implicit conf.int is checked against survival in tests/semantics.R.
COX_CONFIDENCE = r.number("0.95")


def summaries(source, level, parameter=None):
    """Collect visible summary(coxph(...)) calls, ignoring only the new option."""
    tokens = list(r.lex(source))
    w = [t.text for t in tokens]
    _, _, matched = r_edges.delimiters(tokens)
    pairs = {start: end for end, start in matched.items()}
    calls = Counter()
    for i, word in enumerate(w):
        if word != "summary" or (i and w[i-1] in ("$", "@", "::", ":::")):
            continue
        if i+1 not in pairs or w[i+1] != "(":
            continue
        end = pairs[i+1]
        j = i+2
        if w[j:j+2] == ["survival", "::"]:
            j += 2
        if w[j:j+2] != ["coxph", "("]:
            continue
        stop = pairs[j+1]+1
        option = w[stop:end]
        if parameter:
            if option != [",", "conf.int", "=", parameter]:
                return None
        elif not option:
            if level != COX_CONFIDENCE:
                return None
        elif len(option) != 4 or option[:3] != [",", "conf.int", "="] or r.number(option[3]) != level:
            return None
        calls[tuple(w[i+2:stop])] += 1
    return calls


def formal_default(h, name):
    """Read a new literal formal. Allow other uses only in validation checks."""
    tokens = list(r.lex(h.new))
    w = [t.text for t in tokens]
    missing, _, matched = r_edges.delimiters(tokens)
    end = missing[0]
    if w[:end].count(name) != 1:
        return None
    i = w.index(name)
    if (not i or w[i-1] != "," or w[i+1] != "=" or i+3 > end or w[i+3] not in (",", ")")
            or not re.fullmatch(r"0?\.\d{1,6}", w[i+2])
            or h.new_start + h.new.count("\n", 0, tokens[i].start) not in h.added
            or any(start < i < stop for stop, start in matched.items())):
        return None
    pairs = {start: stop for stop, start in matched.items()}
    check_end = end
    for j in range(end+1, len(w)):
        if w[j] == "stopifnot" and j+1 in pairs and w[j+1] == "(":
            check_end = pairs[j+1]
        if w[j] != name:
            continue
        if j >= check_end:
            return None
        numeric = w[j-2:j] in (["is.numeric", "("], ["is_numeric_single", "("]) and w[j+1] == ")"
        if not numeric and w[j-2:j] != ["0", "<"] and w[j+1:j+3] != ["<", "1"]:
            return None
    return r.number(w[i+2])


def confidence_edits(parts):
    """Follow one new report level through all its visible uses, in order."""
    forwards = []
    for p in parts:
        h = p.hunk
        if p.method == "r-arguments" and p.scope and not h.removed and len(h.added) == 1:
            line = h.new.split("\n")[min(h.added)-h.new_start]
            words = [t.text for t in r.lex(line)]
            if words and LEVEL.fullmatch(words[0]) and words == [words[0], "=", words[0], ","]:
                forwards.append((p, words[0]))
    if len(forwards) != 1:
        return
    forward, name = forwards[0]
    level = None
    sent = received = summarized = False
    labels = []
    for part in parts:
        h = part.hunk
        if any(t.text == name for t in r.lex(h.old)):
            return
        tokens = list(r.lex(h.new))
        w = [t.text for t in tokens]
        if any(word in ("summary", "coxph", "paste0") and w[i+1] in ("<-", "=")
               for i, word in enumerate(w[:-1])):
            return
        if name not in w:
            continue
        if part.method == "r-formals":
            value = formal_default(h, name)
            if not value or received:
                return
            if level is None:
                level = value
            elif sent and value == level:
                received = True
            else:
                return
        elif part.method == "r-arguments" and part.scope:
            if not level:
                return
            missing, _, matched = r_edges.delimiters(tokens)
            first, end = w.index(name), missing[0]
            edit = reporting_edit(part, name, level)
            opening = matched.get(end-1)
            if (part is forward and edit == "forward" and w.count(name) == 2
                    and 0 < first < end and w[first-1] == ","
                    and not any(a < first < b for b, a in matched.items())):
                sent = True
            elif (edit == "label" and summarized and w.count(name) == 1
                  and opening in (first-1, first-2) and w[opening-2:opening] == [",", "paste0"]
                  and sum(r.text_literal([x]) is not None for x in w[:first]) >= 2):
                labels.append(part)
            else:
                return
        elif received:
            calls = summaries(h.new, level, name)
            if not calls or sum(calls.values()) != w.count(name) or summaries(h.old, level) != calls:
                return
            summarized = True
        else:
            return
    if labels:
        for part in [forward, *labels]:
            part.evidence = "confidence-default"
            part.scope = None


def test_moves(parts):
    """Cancel only known, unpaired survival facts inside identical moved tests."""
    # Include repeated titles in the uniqueness check, even when cropped.
    by_title = defaultdict(lambda: ([], []))
    for part in parts:
        h = part.hunk
        for side, (source, start, edits) in enumerate(((h.old, h.old_start, h.removed),
                                                       (h.new, h.new_start, h.added))):
            if "test_that" not in source:
                continue
            tokens = list(r.lex(source))
            w = [t.text for t in tokens]
            _, _, matched = r_edges.delimiters(tokens)
            pairs = {a: b for b, a in matched.items()}
            breaks = [i for i, c in enumerate(source) if c == "\n"]
            for i, word in enumerate(w):
                if word != "test_that" or w[i+1:i+2] != ["("] or w[i+3:i+5] != [",", "{"]:
                    continue
                title = r.text_literal(w[i+2:i+3])
                if not title:
                    continue
                end = pairs.get(i+1)
                group = by_title[title][side]
                group.append(None)
                if end is None or pairs.get(i+4) != end-1 or part.method not in ("r-test-block", None):
                    continue
                first = start + bisect_right(breaks, tokens[i].start)
                last = start + bisect_right(breaks, tokens[end].start)
                line_start = source.rfind("\n", 0, tokens[i].start)+1
                line_end = source.find("\n", tokens[end].end)
                if (first not in edits or source[line_start:tokens[i].start].strip() not in ("", "testthat::")
                        or source[tokens[end].end:line_end if line_end >= 0 else None].strip()):
                    continue
                group[-1] = (part, first, last, source[line_start:tokens[end].end])

    def pending(part, side, first, last):
        rows = {}
        for i, pair in enumerate(part.matches):
            f = pair[side]
            if not f or f.rule not in SURVIVAL or not first <= f.start <= last:
                continue
            if pair[1-side] or pair[2] or f.value is None or f.end > last:
                return {}
            key = (f.rule, f.key, f.value, f.start-first, f.end-first)
            if key in rows:
                return {}
            rows[key] = i
        return rows

    # Bound the work for generated test suites with thousands of blocks.
    if len(by_title) > 512:
        return
    for left, right in by_title.values():
        if len(left) != 1 or len(right) != 1 or not left[0] or not right[0]:
            continue
        (a, old, stop, before), (b, new, end, after) = left[0], right[0]
        if a is b or before != after:
            continue
        prior, current = pending(a, 0, old, stop), pending(b, 1, new, end)
        if prior and prior.keys() == current.keys():
            for part, indices in ((a, set(prior.values())), (b, set(current.values()))):
                part.matches = [pair for i, pair in enumerate(part.matches) if i not in indices]
            b.moves.append(dict(old_line=old, new_line=new))


def split_candidates(parts, splits):
    """Represent a many-to-one fit with a single ambiguity per affected rule.

    Require a separate confirmed assignment linking these same split edges.
    Preserve the old candidate lines and the two boundary locations for QC.
    """
    if not all(p.evidence == "paired-model-assignment" for p in splits):
        return
    left, right = defaultdict(list), defaultdict(list)
    for part in splits:
        for i, (old, new, ambiguous) in enumerate(part.matches):
            fact = old or new
            if fact.rule not in SURVIVAL or (old and new):
                continue
            if ambiguous or fact.value is None or fact.key[0] not in ("model", "time", "event"):
                return
            (left if old else right)[fact.rule, fact.key].append((part, i, fact))
    if not left or left.keys() != right.keys() or {k[0] for k in left} != SURVIVAL:
        return
    models = [k for k in left if k[1][0] == "model"]
    if len(models) != 1 or len(left) != 3:
        return
    key = models[0]
    scope = key[1][1:]
    if ("BSA-17", ("time", scope)) not in left or ("BSA-18", ("event", scope)) not in left:
        return
    a, b = left[key][0][0], right[key][0][0]
    if a is b or len(left[key]) < 2 or len(right[key]) != 1:
        return
    for part, group, side in ((a, left, 0), (b, right, 1)):
        lines = [f.start for _, _, f in group[key]]
        if len(set(lines)) != len(lines):
            return
        for k, entries in group.items():
            if [f.start for _, _, f in entries] != lines or any(
                    p is not part or f.start != f.end for p, _, f in entries):
                return
            if sum((f.rule, f.key) == k for p in parts for f in (p.after if side else p.before)) != len(lines):
                return
    for k, entries in right.items():
        current = entries[0][2]
        if any(f.value == current.value for _, _, f in left[k]):
            return
    old_indices = {i for entries in left.values() for _, i, _ in entries}
    a.matches = [pair for i, pair in enumerate(a.matches) if i not in old_indices]
    for entries in right.values():
        _, i, current = entries[0]
        b.matches[i] = (None, current, True)
    for p in splits:
        p.candidates = dict(old_lines=[f.start for _, _, f in left[key]], new_line=right[key][0][2].start,
                            old_boundary=p.scope[2], new_boundary=p.scope[1])
        p.scope = None


def repeated_guards(parts):
    """A repeated literal test title cannot identify a unique prior guard.

    Require isolated replacements with identical old and new signatures
    across tests. Preserve every changed location and its candidate lines.
    """
    groups = defaultdict(list)
    counts = Counter()
    for p in parts:
        for fact in p.before + p.after:
            if fact.rule == "BSA-02":
                counts[fact.key] += 1
        if len(p.matches) != 1 or p.method != "r-test-block":
            continue
        old, new, ambiguous = p.matches[0]
        if not old or not new or ambiguous or new.rule != "BSA-02" or old.key != new.key:
            continue
        scope = new.key[0]
        if (len(scope) == 1 and r.text_literal(scope[0]) and old.value is not None
                and new.value is not None and old.value != new.value):
            groups[new.key].append((p, old, new))
    for key, group in groups.items():
        if (not 2 <= len(group) <= 32 or counts[key] != 2*len(group)
                or len({(a.value, b.value) for _, a, b in group}) != 1):
            continue
        candidates = tuple(old.start for _, old, _ in group)
        # As in the whole-file matcher, emit each key at its first occurrence.
        for p, _, new in group:
            p.guard_candidates, p.guard_line = candidates, new.start
            p.matches = []
        group[0][0].matches = [(None, new, True) for _, _, new in group]


def moved_dynamic_skip(parts):
    """Locate the unique prior copy of a moved conditional skip. Keep the question."""
    if len(parts) < 2:
        return
    def sites(side, attr, edits, start):
        found = []
        for p in parts:
            h = p.hunk
            changed = getattr(h, edits)
            for fact in getattr(p, attr):
                if fact.rule != "BSA-01" or fact.start not in changed:
                    continue
                if found or fact.value is not None or fact.end-fact.start > 32:
                    return None
                offset = fact.start-getattr(h, start)
                lines = getattr(h, side).split("\n")[offset:offset+fact.end-fact.start+1]
                # A unified diff may share a line containing only the closing
                # delimiter with a different call at the same location.
                if (not lines or any(n not in changed for n in range(fact.start, fact.end))
                        or fact.end not in changed and lines[-1].strip() != ")"):
                    return None
                source = "\n".join(lines).strip()
                try:
                    ts, pairs = r.tokenize(source)
                except SyntaxError:
                    return None
                w = [t.text for t in ts]
                k = 2 if w[:2] == ["testthat", "::"] else 0
                if (w[k:k+1] not in (["skip_if"], ["skip_if_not"]) or w[k+1:k+2] != ["("]
                        or pairs.get(k+1) != len(w)-1):
                    return None
                found.append((p, fact, source))
        return found[0] if found else None

    old = sites("old", "before", "removed", "old_start")
    new = sites("new", "after", "added", "new_start")
    if (not old or not new or old[0] is new[0] or old[1].key != new[1].key or old[2] != new[2]
            or any(a is old[1] for a, _, _ in old[0].matches)):
        return
    p = new[0]
    p.matches = [(old[1], b, False) if a is None and b is new[1] and not ambiguous
                 else (a, b, ambiguous) for a, b, ambiguous in p.matches]


def ambiguous_io(parts):
    """Do not assign a preceding dynamic I/O site if several hunks compete."""
    def groups(attr, edits):
        result = defaultdict(list)
        for i, p in enumerate(parts):
            for fact in getattr(p, attr):
                if (fact.rule in ("BSA-09", "BSA-10") and fact.value is None and
                        (fact.call_line or fact.start) in getattr(p.hunk, edits)):
                    result[fact.rule, fact.key].append((i, fact))
        return result

    prior, current = groups("before", "removed"), groups("after", "added")
    for key, candidates in current.items():
        if (not prior[key] or max(len(prior[key]), len(candidates)) < 2 or
                len({i for i, _ in prior[key]+candidates}) < 2):
            continue
        for i, fact in candidates:
            p = parts[i]
            p.matches = [(None, b, True) if b is fact and (a is None or a.value is None)
                         else (a, b, ambiguous) for a, b, ambiguous in p.matches]


def repeated_predicates(parts):
    """A repeated edit of the same selection need not have a unique prior site."""
    sites = defaultdict(list)
    for i, part in enumerate(parts):
        for j, (prior, current, ambiguous) in enumerate(part.matches):
            if (current and prior and current.rule == prior.rule == "BSA-11"
                    and not ambiguous and prior.key == current.key
                    and prior.value is not None and current.value is not None
                    and prior.value != current.value):
                sites[current.key, prior.value, current.value].append((i, j, current))
    for group in sites.values():
        if len({i for i, _, _ in group}) > 1:
            for i, j, current in group:
                parts[i].matches[j] = None, current, True


def resolve(parts):
    repeated_predicates(parts)
    ambiguous_io(parts)
    moved_dynamic_skip(parts)
    repeated_guards(parts)
    # Cross-hunk title and argument matching requires lexically complete
    # raw strings, including when a local plan recovered an opaque edge.
    if any(p.method in ("r-script-edge", "r-string-end", "r-literal-frame", "r-markup-literal", "r-widget-script-start",
                        "r-widget-script-end", "r-widget-bindings") for p in parts):
        return
    if sum("test_that" in p.hunk.old or "test_that" in p.hunk.new for p in parts) >= 2:
        test_moves(parts)
    splits = [p for p in parts if p.method == "r-function-split"]
    if len(splits) == 2:
        # The first hunk exposes the opening edge, the second the closing edge.
        first, last = (r_edges.delimiters(list(r.lex(p.hunk.new)))[0] for p in splits)
        if not first and last:
            pair_models(parts)
            split_candidates(parts, splits)
    if (sum(p.method == "r-formals" for p in parts) >= 2
            and sum(p.method == "r-arguments" and bool(p.scope) for p in parts) >= 2):
        try:
            confidence_edits(parts)
        except SyntaxError:
            # A cropped line may itself be part of a multiline literal.
            pass
