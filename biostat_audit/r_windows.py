"""Opt-in, digest-bound lookbehind for hidden R calls in a single file."""
import hashlib
from types import SimpleNamespace

from . import patch, r_edges, r_rules as r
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


def complete(parts, lines, extract, match):
    """Only prepend unchanged text through the closest complete call."""
    last_old = last_new = 0
    for p in parts:
        h = p.hunk
        test = p.method == "r-test-block" and p.scope is not None
        if (p.method == "r-arguments" or test) and p.scope:
            limit = min(WINDOW, h.old_start-1-last_old, h.new_start-1-last_new)
            for n in range(1, limit+1):
                prefix = "\n".join(lines[h.new_start-1-n:h.new_start-1]) + "\n"
                try:
                    if test:
                        # A split namespace or member access can make a private
                        # function look like an unqualified testthat assertion.
                        begin = h.new_start-1-n
                        previous = next((row for row in reversed(lines[h.new_start-1-limit:begin])
                                         if row.strip() and not row.lstrip().startswith("#")), "")
                        if previous.partition("#")[0].rstrip().endswith(("::", "$", "@")):
                            continue
                    if not (call_prefix(prefix, h.old, h.old_start, h.removed, test)
                            and call_prefix(prefix, h.new, h.new_start, h.added, test)):
                        continue
                    # Preserve the outer cropped block around a verified assertion.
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
    changes = SimpleNamespace(removed=set().union(*(p.hunk.removed for p in parts)),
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
