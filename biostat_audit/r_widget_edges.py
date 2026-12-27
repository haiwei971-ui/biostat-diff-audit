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
