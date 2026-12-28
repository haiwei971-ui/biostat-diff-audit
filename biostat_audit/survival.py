"""Static R survival checks. Compare expressions without deriving outcome meaning."""
from bisect import bisect_right
import re

from .model import Fact, number
from . import r_rules as r

MODELS = {"coxph", "survfit", "survreg", "survdiff"}
COXPH_OPTIONS = ("ties", "weights", "subset", "na.action")
SURVDIFF_OPTIONS = ("rho", "subset", "na.action")
TTE_SOURCES = {"event_source": "0", "censor_source": "1", "tte_source": None}
TYPES = {"left", "right", "counting", "interval", "interval2"}
DERIVE = {"ifelse", "if_else", "case_when", "is.na", "as.integer", "as.numeric", "as.logical"}
TERMS = {"strata", "cluster", "offset", "frailty", "tt", "I", "log", "factor", "poly", "ns", "pspline"}
ALLOWED_PACKAGES = {
    "strata": "survival", "cluster": "survival", "frailty": "survival", "tt": "survival",
    "pspline": "survival", "Surv": "survival", "offset": "stats", "poly": "stats",
    "ns": "splines", "I": "base", "log": "base", "factor": "base",
    "ifelse": "base", "is.na": "base", "as.integer": "base", "as.numeric": "base",
    "as.logical": "base", "if_else": "dplyr", "case_when": "dplyr",
}
EVENT_TARGETS = ("CNSR", "event", "EVENT", "status", "is_event", "IS_EVENT")
DERIVE_WRAPPERS = {"mutate": ("", "dplyr"), "transmute": ("", "dplyr"), "exprs": ("", "rlang", "admiral")}
OPS = {"+", "-", "*", "/", "^", ":", "!", "==", "!=", ">=", "<=", ">", "<", "&", "|",
       "(", ")", ",", "=", "$", "~"}
NAME = re.compile(r"[A-Za-z_.][\w.]*")


def expression(words, allowed=()):
    """Normalize literals and canonical package prefixes only. No evaluation or algebraic rewrites."""
    if not words or len(words) > 2048 or words[-1] in r.CONTINUE | {"~", ":"}:
        return None
    normalized = []
    idx = 0
    while idx < len(words):
        if (idx + 3 < len(words) and words[idx + 1] == "::" and words[idx + 3] == "("
                and words[idx + 2] in allowed
                and ALLOWED_PACKAGES.get(words[idx + 2]) == words[idx]):
            idx += 2
            continue
        normalized.append(words[idx])
        idx += 1
    words = tuple(normalized)
    out = []
    for i, word in enumerate(words):
        if word == "(" and i and NAME.fullmatch(words[i-1]) and words[i-1] not in allowed:
            return None
        if word in (".", "...", "_", ":::"):
            return None
        if word == "!" and i + 1 < len(words) and words[i + 1] == "!":
            return None
        if word in OPS or NAME.fullmatch(word) or word.startswith(chr(96)):
            out.append(word)
        elif word[0] in ".0123456789":
            n = number(word.removesuffix("L"))
            if n is None:
                return None
            out.append(("number", n))
        elif r.text_literal((word,)) is not None:
            out.append(("literal", r.text_literal((word,))))
        else:
            return None
    return tuple(out)


def endpoint(args, named):
    """Match explicit names first, then the remaining positional arguments of Surv."""
    fields = ["time", "time2", "event", "type", "origin"]
    free = [name for name in fields if name not in named]
    if len(args) > len(free) or set(named).difference(fields):
        return None, None
    parts = {**named, **dict(zip(free, args))}
    kind = r.text_literal(parts["type"]) if "type" in parts else "implicit"
    end = parts.get("time2")
    event = parts.get("event")
    if event is None and end is not None and kind not in ("interval2", "interval", "counting"):
        end, event = None, end
    start = expression(parts.get("time"))
    stop = expression(end) if end is not None else ()
    status = expression(event) if event is not None else ("<omitted>",)
    origin = parts.get("origin", ("0",))
    zero = number(origin[0].removesuffix("L")) if len(origin) == 1 else None
    if (kind not in TYPES | {"implicit"} or start is None or stop is None or zero is None
            or kind in ("counting", "interval", "interval2") and end is None
            or kind in ("counting", "interval") and event is None
            or kind in ("left", "right") and end is not None
            or kind == "interval2" and event is not None):
        return None, status
    return (start, stop, kind, zero), status


def formula(parts):
    if not parts or parts.count("~") != 1:
        return None
    idx = parts.index("~")
    left, right = parts[:idx], parts[idx+1:]
    if left[:2] == ("survival", "::"):
        left = left[2:]
    if left[:2] == ("Surv", "(") and left[-1:] == (")",):
        # Time and status have their own observations. Do not count the same edit twice.
        depth = 0
        for i, token in enumerate(left[1:], 1):
            depth += (token == "(") - (token == ")")
            if depth == 0 and i != len(left)-1:
                return None
        response = ("<Surv>",)
    else:
        response = expression(left)
    terms = expression(right, TERMS)
    return (response, terms) if response and terms else None


def findings(source, first, tokens, words, pairs, breaks):
    """Keep all intermediate expression tokens private to this hunk."""
    facts = []
    enclosing = []
    model_scopes = {}

    def add(rule, key, value, i, end, *, implicit=False):
        facts.append(Fact(rule, key, value, first + bisect_right(breaks, tokens[i].start),
                          first + bisect_right(breaks, tokens[max(i, end)].start),
                          implicit=implicit))

    for i, name in enumerate(words[:-1]):
        while enclosing and enclosing[-1][0] <= i:
            enclosing.pop()
        if i in pairs:
            enclosing.append((pairs[i], i))
            continue
        if name in EVENT_TARGETS and words[i+1] in ("<-", "="):
            opening = enclosing[-1][1] if enclosing else None
            if opening is not None and words[opening] != "{":
                wrapper = words[opening-1] if words[opening] == "(" and opening else ""
                if wrapper not in DERIVE_WRAPPERS:
                    continue
                pkg = words[opening-3] if opening >= 3 and words[opening-2] == "::" else ""
                if pkg not in DERIVE_WRAPPERS[wrapper]:
                    continue
            stop = r.expression_end(words, tokens, pairs, source, i+2)
            rhs = tuple(words[i+2:stop])
            is_bool_event = name in ("is_event", "IS_EVENT") and (
                rhs in (("TRUE",), ("FALSE",)) or any(w in ("!", "==", "!=", "<", "<=", ">", ">=") for w in rhs)
            )
            if name == "CNSR" or "CNSR" in rhs or is_bool_event:
                target = tuple(words[i-2:i+1]) if i >= 2 and words[i-1] == "$" else (name,)
                add("BSA-18", ("coding", target), expression(rhs, DERIVE), i, stop-1)
            continue
        if name in TTE_SOURCES and words[i+1] == "(":
            if i and words[i-1] in ("$", "@", ":::"):
                continue
            start = i
            if i and words[i-1] == "::":
                if i < 2 or words[i-2] != "admiral":
                    continue
                start = i-2
            end = pairs[i+1]
            _, named = r.arguments(words, i+2, end, pairs)
            assignment = not enclosing or words[enclosing[-1][1]] == "{"
            target = words[start-2] if assignment and start >= 2 and words[start-1] in ("<-", "=") else ""
            if "censor" in named:
                censor_expr = expression(named["censor"])
                add("BSA-18", ("tte_censor", target), censor_expr, i, end)
            elif TTE_SOURCES[name] is not None:
                add("BSA-18", ("tte_censor", target), expression((TTE_SOURCES[name],)), i, end, implicit=True)
            if "filter" in named:
                filter_expr = expression(named["filter"], DERIVE)
                add("BSA-18", ("tte_filter", target), filter_expr, i, end)
            if "date" in named:
                date_expr = expression(named["date"], DERIVE)
                add("BSA-17", ("tte_date", target), date_expr, i, end)
            continue
        if name not in MODELS | {"Surv"} or words[i+1] != "(":
            continue
        if i and words[i-1] in ("$", "@", ":::"):
            continue
        start = i
        if i and words[i-1] == "::":
            if i < 2 or words[i-2] != "survival":
                continue
            start = i-2
        end = pairs[i+1]
        args, named = r.arguments(words, i+2, end, pairs)
        assignment = not enclosing or words[enclosing[-1][1]] == "{"
        target = words[start-2] if assignment and start >= 2 and words[start-1] in ("<-", "=") else ""
        if name in MODELS:
            model_scopes[i+1] = (name, target)
            form = named.get("formula", args[0] if args else None)
            add("BSA-19", ("model", name, target), formula(form), i, end)
            if name == "coxph":
                present = [(opt, expression(named[opt], DERIVE)) for opt in COXPH_OPTIONS if opt in named]
                if present:
                    value = None if any(v is None for _, v in present) else tuple(present)
                    add("BSA-19", ("coxph_options", target), value, i, end)
            elif name == "survdiff":
                present = [(opt, expression(named[opt], DERIVE)) for opt in SURVDIFF_OPTIONS if opt in named]
                if present:
                    value = None if any(v is None for _, v in present) else tuple(present)
                    add("BSA-19", ("survdiff_options", target), value, i, end)
            continue

        if enclosing and enclosing[-1][1] in model_scopes:
            target = model_scopes[enclosing[-1][1]]
        time, status = endpoint(args, named)
        add("BSA-17", ("time", target), time, i, end)
        add("BSA-18", ("event", target), status, i, end)
        # Also cover a formula created separately from the model call.
        if (end+1 < len(words) and words[end+1] == "~"
                and (not enclosing or words[enclosing[-1][1]] == "{")):
            stop = r.expression_end(words, tokens, pairs, source, end+2)
            add("BSA-19", ("formula", target), formula(tuple(words[start:stop])), i, stop-1)
    return facts
