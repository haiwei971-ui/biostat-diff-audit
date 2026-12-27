"""Conservative margins for UI code, including shared multiline string delimiters."""
import re

from . import r_rules as r
from .r_edges import require
from .r_sequences import check_ends


def recover(hunk, lead, tail):
    """Accept only unchanged non-R string edges and fully visible R edits."""
    require(min(lead, tail) >= 3 and min(hunk.old_start, hunk.new_start) > 1)
    rows = hunk.old.split("\n")
    if rows[-1].rstrip().endswith("$"):
        method, prefix, suffix = "r-widget-member", "", ".__member__)}"
    elif rows[0].strip() == "});" and rows[1].strip() == '",':
        method, prefix, suffix = "r-widget-bindings", '(("', ""
    elif rows[-2].strip() == '"' and re.fullmatch(r"\s*// [A-Za-z ]+", rows[-1]):
        method, prefix, suffix = "r-widget-script-start", "(", '")})'
    elif rows[0].strip().startswith("</") or rows[-1].strip().startswith("<"):
        return markup(hunk, lead, tail)
    else:
        require(re.fullmatch(r"\s*[a-zA-Z]\w*\.appendChild\(\w+\);", rows[0])
                and rows[1].strip() == '"' and rows[2].strip() == ")")
        method, prefix, suffix = "r-widget-script-end", '("', ")"

    def signature(src):
        raw = prefix+src+suffix
        tokens, pairs = r.tokenize(raw)
        w = [t.text for t in tokens]
        check_ends(w)
        # Synthetic delimiters may complete a string only in shared context.
        start = len(prefix)+sum(len(s)+1 for s in rows[:lead])
        stop = len(raw)-len(suffix)-len("\n".join(rows[-tail:]))
        require(all(not (t.start < start < t.end or t.start < stop < t.end) for t in tokens))
        if method == "r-widget-member":
            require(w[1:4] == ["<-", "function", "("] and 3 in pairs and pairs.get(pairs[3]+1) == len(w)-1
                    and w[-4:] == ["$", ".__member__", ")", "}"] and "tagList" in w
                    and w[-15:-12] == ["htmltools", "::", "tagQuery"])
            return w[:pairs[3]+2], w[w.index("tagList"):]
        if method == "r-widget-bindings":
            require(pairs.get(0) == len(w)-1 and pairs.get(1) == len(w)-2 and w[3] == ",")
            args, named = r.arguments(w, 4, len(w)-2, pairs)
            require(not named and len(args) >= 3 and all(a[:2] == ("ns", "(") and len(a) == 4
                    and r.text_literal(a[2:3]) and a[-1] == ")" for a in args))
            return len(args), args[0], args[-1]
        if method == "r-widget-script-start":
            require(pairs.get(0) == len(w)-1 and pairs.get(3) == len(w)-2
                    and r.text_literal(w[1:2]) and w[2:4] == [",", "{"]
                    and w[-8:-4] == ["app_driver", "$", "run_js", "("] and w[-4].startswith('"'))
            return w[:4], w[-8:]
        require(w[2:8] == [")", "app_driver", "$", "wait_for_idle", "(", "timeout"] or
                w[2:8] == [")", "app_driver", "$", "wait_for_idle", "(", ")"])
        end = pairs.get(6)
        require(end and w[end+1:end+5] == ["testthat", "::", "expect_identical", "("]
                and pairs.get(end+4) == len(w)-1 and w[7:end] in ([], ["timeout", "=", "default_idle_timeout"]))
        return w[end+1:]

    require(signature(hunk.old) == signature(hunk.new))
    return method, prefix, suffix


def markup(hunk, lead, tail):
    """Keep identical HTML text opaque, accepting only a title or pipe edit."""
    a, b = (body.split("\n") for body in (hunk.old, hunk.new))
    require(min(lead, tail) >= 3 and len(a) == len(b) == lead+tail+1)
    if re.fullmatch(r"</[A-Za-z][\w-]*>", a[0].strip()):
        # The string and its call both end before the edited pipeline.
        require(min(hunk.old_start, hunk.new_start) > 1 and a[1].strip() == "')" and not a[2].strip())
        left, right = ([t.text for t in r.lex(seq[lead])] for seq in (a, b))
        require(left != right and all(x == y or {x, y} == r.PIPES
                                      for x, y in zip(left, right, strict=True)))
        require(len(left) > 5 and left[1] == "<-" and left[3] in r.PIPES)
        require(a[lead+1].lstrip().startswith("expect_") and a[lead+2].strip() == "})")
        prefix, suffix = "({('", ""
    else:
        # The only edit before a clipped literal is a separate title argument.
        # The quote, helper and assignment target are visible on both sides.
        require(all(re.fullmatch(r"\s*<[A-Za-z/][^'\\]*>\s*", line) for line in a[-tail:]))
        header = [t.text for t in r.lex(a[lead-1])]
        require(len(header) == 5 and header[:2] == ["test_that", "("]
                and r.text_literal(header[2:3]) and header[3:] == [",", "{"])
        beginning = "".join(a[:lead-1]).strip()
        require(beginning in ("", "})") and (not beginning or hunk.old_start > 1))
        calls = []
        for lines in (a, b):
            line = lines[lead].rstrip()
            require(line.endswith("'"))
            calls.append([t.text for t in r.lex(line[:-1])])
        small, large = sorted(calls, key=len)
        require(len(small) == 4 and r.field_name(small[:1]) and small[1:] == ["<-", "minimal_html", "("])
        require(len(large) == 6 and large[:4] == small and r.text_literal(large[4:5]) and large[5] == ",")
        prefix, suffix = ("({" if beginning else ""), "\n')\n})"
    for body in (hunk.old, hunk.new):
        tokens, _ = r.tokenize(prefix + body + suffix)
        check_ends([t.text for t in tokens])
    return "r-markup-literal", prefix, suffix
