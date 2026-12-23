"""Conservative token scanner for a small subset of R calls, not an R evaluator."""
import re
from bisect import bisect_right

from .model import Fact, number, path_value

TOKEN = re.compile(
    r"""(?P<space>\s+|\#[^\n]*)|(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"""|(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?L?)"""
    r"""|(?P<name>[A-Za-z_.][\w.]*)|(?P<op>:::|::|<-|==|!=|>=|<=|\|>|%>%|.)"""
)
PAIRS = {")": "(", "]": "[", "}": "{"}
ENVIRONMENT = {
    "skip_on_cran", "skip_on_os", "skip_on_ci", "skip_on_covr", "skip_on_bioc",
    "skip_if_not_installed", "skip_on_github_actions", "skip_on_appveyor",
}
CALLS = {"skip", "skip_if", "skip_if_not", "expect_equal", "mean",
         "write.csv", "write.table", "write.csv2", "saveRDS", "writeLines"} | ENVIRONMENT


def tokenize(source):
    if re.search(r'\b[rR]["\']-*[({\[]', source):
        raise SyntaxError("raw string")
    tokens, match, stack = [], {}, []
    for token in TOKEN.finditer(source):
        if token.lastgroup == "space":
            continue
        s = token.group()
        if s in ("'", '"', chr(96)):
            raise SyntaxError("unsupported string or quoted name")
        if s in PAIRS.values():
            stack.append(len(tokens))
            if len(stack) > 100:
                raise SyntaxError("nesting limit")
        elif s in PAIRS:
            if not stack or tokens[stack[-1]].group() != PAIRS[s]:
                raise SyntaxError("unbalanced group")
            match[stack.pop()] = len(tokens)
        tokens.append(token)
    if stack or tokens and tokens[-1].group() in ("<-", "=", "|>", "%>%", ",", "::"):
        raise SyntaxError("partial expression")
    return tokens, match


def arguments(words, start, end, pairs):
    args, named = [], {}
    i = left = start
    while i <= end:
        if i == end or words[i] == ",":
            value = tuple(words[left:i])
            if len(value) >= 2 and value[1] == "=":
                if value[0] in named:
                    raise SyntaxError("duplicate named argument")
                named[value[0]] = value[2:]
            elif value:
                args.append(value)
            left = i + 1
        i = pairs.get(i, i) + 1
    return args, named


def extract(source, first):
    tokens, pairs = tokenize(source)
    words = [t.group() for t in tokens]
    breaks = [i for i, c in enumerate(source) if c == "\n"]
    facts = []
    blocks = []
    for i, name in enumerate(words[:-1]):
        if words[i+1] != "(":
            continue
        end = pairs[i+1]
        if name not in CALLS and name not in ("test_that", "if"):
            continue
        prev = words[i-1] if i else ""
        if prev in ("$", "@", ":::"):
            continue
        package = words[i-2] if prev == "::" and i >= 2 else ""
        args, named = arguments(words, i+2, end, pairs)
        blocks = [(stop, desc) for stop, desc in blocks if stop >= i]
        if name == "test_that":
            blocks.append((end, args[0] if args else ()))
            continue
        if name == "if":
            body = end + 1
            if body < len(words):
                blocks.append((pairs.get(body, body + 2), None))
            continue
        scope = tuple(desc for stop, desc in blocks if stop > i and desc is not None)
        guarded = any(stop >= i and desc is None for stop, desc in blocks)
        def get(label, pos=None):
            if label in named:
                return named[label]
            return args[pos] if pos is not None and pos < len(args) else None

        def add(rule, key, value):
            begin = first + bisect_right(breaks, tokens[i].start())
            last = first + bisect_right(breaks, tokens[end].start())
            facts.append(Fact(rule, (scope, *key), value, begin, last))

        if name in ENVIRONMENT or name in ("skip", "skip_if", "skip_if_not", "expect_equal"):
            if package and package != "testthat":
                continue
            if name == "expect_equal":
                tol = named.get("tolerance")
                value = "default" if tol is None else number(tol[0]) if len(tol) == 1 else None
                left, right = get("object", 0), get("expected", 1)
                add("BSA-03", (left, right), value if left and right else None)
            elif name in ENVIRONMENT:
                add("BSA-02", (name,), None if guarded else tuple(words[i+2:end]))
            elif name == "skip":
                add("BSA-01", (), None if guarded else "always")
            else:
                condition = get("condition", 0)
                if condition not in (("TRUE",), ("FALSE",)):
                    add("BSA-01", (), None)
                elif (condition == ("TRUE",)) == (name == "skip_if"):
                    add("BSA-01", (), None if guarded else "always")
        elif name == "mean" and package in ("", "base"):
            obj = get("x", 0)
            flag = get("na.rm", 2)
            value = {None: False, ("FALSE",): False, ("TRUE",): True}.get(flag)
            if not obj or "..." in words[i+2:end] or any(k.startswith("na.") and k != "na.rm" for k in named):
                value = None
            add("BSA-05", (obj,), value)
        elif name in ("write.csv", "write.csv2", "write.table", "saveRDS", "writeLines"):
            allowed = "base" if name in ("saveRDS", "writeLines") else "utils"
            if package and package != allowed:
                continue
            dest = get("con" if name == "writeLines" else "file", 1)
            value = None
            if dest and len(dest) == 1:
                s = dest[0]
                if s[0] in ("'", '"') and "\\" not in s:
                    value = path_value(s[1:-1])
            add("BSA-10", (name,), value)
    return facts
