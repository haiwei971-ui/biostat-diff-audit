"""Opt-in, digest-bound lookbehind for hidden R calls in a single file."""
import hashlib
from types import SimpleNamespace

from . import patch, r_edges, r_evidence, r_rules as r
from .r_context import SURVIVAL
from .survival import TTE_SOURCES

WINDOW = 12


def verify(hunks, image, digest):
    """Validate every after-side line and the gaps between edits before use."""
    if (not isinstance(image, bytes) or len(image) > patch.LIMIT or b"\0" in image
            or hashlib.sha256(image).hexdigest() != digest):
        raise ValueError("Expected a bounded, digest-matched after-image")
    lines = image.decode("utf-8").replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    if len(lines) > patch.LINE_LIMIT or any(len(s) > 32000 or "\r" in s for s in lines):
        raise ValueError("Invalid after-image")
    old_end = new_end = 0
    for h in hunks:
        if h.language != "r" or h.file_id != 1:
            raise ValueError("Expected one modified R file")
        # Both sides must have a line anchor for the same unchanged prefix.
        a, b = h.old_start-1, h.new_start-1
        if a < 0 or b < 0 or not h.old or not h.new or a-old_end != b-new_end:
            raise ValueError("Expected nonempty, aligned ranges")
        old_end, new_end = a+h.old.count("\n")+1, b+h.new.count("\n")+1
        if new_end > len(lines) or "\n".join(lines[b:new_end]) != h.new:
            raise ValueError("After-image does not match the patch")
    return lines


def declaration_prefix(prefix, body):
    """Resolve a split only when both complete top-level definitions are visible."""
    source = prefix+body
    tokens, pairs = r.tokenize(source)
    if not tokens or tokens[0].start >= len(prefix):
        return None
    names = r_edges.complete_functions(source, tokens, pairs)
    if tokens[pairs[3]+1].start >= len(prefix) or len(names) != len(set(names)):
        return None
    return names


def comparison_prefix(prefix, body):
    """Locate an enclosing equality assertion around a cropped second argument."""
    tokens = list(r.lex(body))
    missing, stack, _ = r_edges.delimiters(tokens)
    left = "".join(tokens[i].text for i in missing)
    if stack or left not in ("))", "))})") or missing[-1] != len(tokens)-1:
        return None
    source = prefix + body[:tokens[missing[1]].end]
    ts, pairs = r.tokenize(source)
    w = [t.text for t in ts]
    i = 2 if w[:2] == ["testthat", "::"] else 0
    if (w[i:i+2] != ["expect_equal", "("] or ts[i+1].start >= len(prefix)
            or pairs.get(i+1) != len(ts)-1):
        return None
    args, named = r.arguments(w, i+2, len(ts)-1, pairs)
    flag = named.pop("ignore_attr", None)
    if len(args) != 2 or flag not in (None, ("TRUE",), ("FALSE",)):
        return None
    return source, args, named, flag


def settings_prefix(prefix, body):
    """Identify a complete named list registration or a data.frame option edit."""
    source = prefix + body
    ts, pairs = r.tokenize(source)
    w = [t.text for t in ts]
    i = 2 if w[1:2] == ["<-"] and r.field_name(w[:1]) else 0
    package = ""
    if w[i+1:i+2] == ["::"]:
        package = w[i]
        i += 2
    if w[i+1:i+2] != ["("] or ts[i+1].start >= len(prefix):
        return None
    close = pairs[i+1]
    if ts[close].start < len(prefix):
        return None
    args, fields = r.arguments(w, i+2, close, pairs)
    if args or not fields or not all(fields.values()):
        return None
    tail = w[close+1:]
    if w[i] == "data.frame" and package in ("", "base"):
        flag = fields.pop("stringsAsFactors", None)
        if not fields or flag not in (None, ("TRUE",), ("FALSE",)):
            return None
        return "verified-frame-option", fields, flag, tail
    key = {"set_pred": "value", "set_encoding": "options"}.get(w[i])
    if not key or package not in ("", "parsnip") or tail:
        return None
    nested = fields.pop(key, ())
    op = close-len(nested)+1
    if (not {"model", "eng", "mode"} <= fields.keys() or nested[:2] != ("list", "(")
            or pairs.get(op) != close-1 or ts[op].start >= len(prefix)):
        return None
    positional, settings = r.arguments(w, op+1, close-1, pairs)
    if positional or not settings or not all(settings.values()):
        return None
    return "verified-registration-list", fields, settings, tail


def verify_scope(part, prefix, n, extract, match):
    """Resolve a boundary only if the supported rule matches are preserved."""
    h = part.hunk
    if part.method == "r-function-split":
        a, b = (declaration_prefix(prefix, body) for body in (h.old, h.new))
        if not (a and b and a[0] == b[0] and {len(a), len(b)} == {1, 2}):
            return False
        sources = prefix+h.old, prefix+h.new
        evidence = "verified-function-boundaries"
    elif part.method == "r-arguments" and "ignore_attr" not in h.old and "ignore_attr" not in h.new:
        x, y = (settings_prefix(prefix, body) for body in (h.old, h.new))
        if not (x and y and x[:2] == y[:2] and x[2] != y[2] and x[3] == y[3]):
            return False
        sources = prefix+h.old, prefix+h.new
        evidence = x[0]
    else:
        x, y = (comparison_prefix(prefix, body) for body in (h.old, h.new))
        if not (x and y and x[1:3] == y[1:3] and x[3] != y[3]):
            return False
        sources = x[0], y[0]
        evidence = "verified-comparison-option"
    old = extract(sources[0], h.old_start-n)
    new = extract(sources[1], h.new_start-n)

    def signals(matches):
        # A restored function can change the local scope key. Require the
        # same matched values, rules, ambiguity and locations in order.
        def signal(f):
            return (f.rule, f.value, f.start, f.end) if f else None
        return [(signal(a), signal(b), ambiguous) for a, b, ambiguous in matches]

    if signals(match(old, new, h)) != signals(part.matches):
        return False
    part.prefix_lines, part.scope, part.evidence = n, None, evidence
    return True


def complete(parts, lines, extract, match):
    """Only prepend unchanged text through the closest complete call or definition."""
    last_old = last_new = 0
    for index, p in enumerate(parts):
        h = p.hunk
        test = p.method == "r-test-block"
        option = p.method in ("r-arguments", "r-outer-option") and ("ignore_attr" in h.old or "ignore_attr" in h.new)
        settings = p.method == "r-arguments" and not option
        split = p.method == "r-function-split" and not p.evidence
        called = p.method in ("r-forwarded-fields", "r-test-arguments")
        join = r_evidence.candidate(p)
        limit = min(WINDOW, h.old_start-1-last_old, h.new_start-1-last_new)
        if p.scope and settings and index:
            try:
                r_evidence.verified_vector(parts[index-1], p, lines, limit)
            except SyntaxError:
                pass
        if join or p.scope and (settings or test or option or split or called):
            for n in range(1, limit+1):
                begin = h.new_start-1-n
                prefix = "\n".join(lines[begin:h.new_start-1]) + "\n"
                try:
                    # Reject a split qualifier outside the proposed prefix.
                    previous = next((row for row in reversed(lines[h.new_start-1-limit:begin])
                                     if row.strip() and not row.lstrip().startswith("#")), "")
                    if previous.partition("#")[0].rstrip().endswith(("::", "$", "@")):
                        continue
                    if option and begin and not previous.strip():
                        # An unknown qualifier just beyond the window cannot
                        # establish the start of a standalone expression.
                        continue
                    if join:
                        window = "\n".join(lines[h.new_start-1-limit:h.new_start-1])
                        r_evidence.locate_join(p, prefix, window, n, extract, match)
                        break
                    if (called or (settings and "case_when" in prefix)) and (not begin or previous.strip()):
                        if r_evidence.verify_caller(p, prefix, n, extract):
                            break
                    if called:
                        continue
                    if option or split:
                        if verify_scope(p, prefix, n, extract, match):
                            break
                        continue
                    if settings and (not begin or previous.strip()) and verify_scope(p, prefix, n, extract, match):
                        break
                    if not (call_prefix(prefix, h.old, h.old_start, h.removed, test)
                            and call_prefix(prefix, h.new, h.new_start, h.added, test)):
                        continue
                    pad = "({" if test else ""
                    old = extract(pad + prefix + h.old, h.old_start-n)
                    new = extract(pad + prefix + h.new, h.new_start-n)
                except (SyntaxError, ValueError, RecursionError, OverflowError):
                    continue
                p.before, p.after = old, new
                p.matches = list(match(old, new, h))
                p.prefix_lines, p.scope = n, None
                break
        last_old = max(h.removed, default=last_old)
        last_new = max(h.added, default=last_new)


def call_prefix(prefix, body, start, edits, test):
    """Require a visible call opener spanning from the prefix through the edit."""
    if test:
        ts = list(r.lex(body))
        missing, _, _ = r_edges.delimiters(ts)
        if not missing or ts[missing[0]].text != ")":
            return False
        body = body[:ts[missing[0]].end]
    tokens, pairs = r.tokenize(prefix+body)
    w = [t.text for t in tokens]
    i = 2 if w[1:2] in (["<-"], ["="]) and r.field_name(w[:1]) else 0
    package = ""
    if w[i+1:i+2] == ["::"]:
        package = w[i]
        i += 2
    if i >= len(w):
        return False
    if test:
        if w[i] != "expect_equal" or package not in ("", "testthat") or pairs.get(i+1) != len(w)-1:
            return False
    elif not ((w[i] == "list" and package in ("", "base"))
              or (w[i] in TTE_SOURCES and package in ("", "admiral"))):
        return False
    if w[i+1:i+2] != ["("] or tokens[i+1].start >= len(prefix):
        return False
    close = tokens[pairs[i+1]].start - len(prefix)
    return close >= 0 and start + body.count("\n", 0, close) >= max(edits, default=start)


def group_sources(parts, match):
    """Reconsider competing source arguments made visible by the prefix.

    Keep all unrelated local matches. Match the revealed keys in file order
    with the same ambiguity handling as a complete R extraction.
    """
    keys = {(f.rule, f.key) for p in parts if p.prefix_lines for f in p.before+p.after
            if f.rule in SURVIVAL and f.key[0] in ("tte_censor", "tte_filter", "tte_date")}
    if not keys:
        return False

    def relevant(f):
        return (f.rule, f.key) in keys

    # Do not let a broader candidate pool dilute a known local change.
    if any(old and new and relevant(new) and old.value is not None and new.value is not None
           and old.value != new.value for p in parts for old, new, _ in p.matches):
        return False
    changes = SimpleNamespace(old_start=parts[0].hunk.old_start, new_start=parts[0].hunk.new_start,
                              removed=set().union(*(p.hunk.removed for p in parts)),
                              added=set().union(*(p.hunk.added for p in parts)))
    before = [f for p in parts for f in p.before if relevant(f)]
    after = [f for p in parts for f in p.after if relevant(f)]
    merged = list(match(before, after, changes))
    # R's extractor emits survival facts before ordinary predicates. Preserve
    # the matcher's key order even for interleaved repeated calls.
    for p in parts:
        p.matches = [pair for pair in p.matches if not relevant(pair[1] or pair[0])]
    target = next(p for p in parts if any(relevant(f) for f in p.before+p.after))
    target.matches.extend(merged)
    return True
