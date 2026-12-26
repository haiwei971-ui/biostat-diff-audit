"""Corroborate cropped R edits with other parsed hunks of the same file.

Only visible tokens and existing rule facts participate. Leave the local
matches and scope requests in place whenever the evidence is incomplete.
"""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from . import r_edges, r_rules as r
from .model import Fact
from .patch import Hunk


@dataclass
class Analysis:
    hunk: Hunk
    before: list[Fact]
    after: list[Fact]
    matches: list[tuple]
    method: str | None = None
    scope: tuple | None = None
    evidence: str | None = None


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


def resolve(parts):
    splits = [p for p in parts if p.method == "r-function-split"]
    if len(splits) == 2:
        # The first hunk exposes the opening edge, the second the closing edge.
        first, last = (r_edges.delimiters(list(r.lex(p.hunk.new)))[0] for p in splits)
        if not first and last:
            pair_models(parts)
    if (sum(p.method == "r-formals" for p in parts) >= 2
            and sum(p.method == "r-arguments" and bool(p.scope) for p in parts) >= 2):
        try:
            confidence_edits(parts)
        except SyntaxError:
            # A cropped line may itself be part of a multiline literal.
            pass
