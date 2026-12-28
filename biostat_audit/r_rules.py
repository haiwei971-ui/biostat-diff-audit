"""Conservative token scanner for a small subset of R calls, not an R evaluator."""
import re
from bisect import bisect_right
from decimal import Decimal
from typing import NamedTuple

from .inference import is_denominator_name, is_filter_name
from .model import Fact, number, path_value

TOKEN = re.compile(
    r"""(?P<space>\s+|\#[^\n]*)|(?P<raw>[rR]["'])"""
    r"""|(?P<string>"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*')"""
    r"""|(?P<quoted>\x60(?:\\[\s\S]|[^\x60\\])+\x60)"""
    r"""|(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?L?)"""
    r"""|(?P<name>[A-Za-z_.][\w.]*)|(?P<op>:::|::|<-|==|!=|>=|<=|\|>|%>%|.)"""
)
RAW_OPEN = re.compile(r"""[rR](["'])(-*)([({\[])""")
SIMPLE_NAME = re.compile(r"(?:[A-Za-z]|\.(?!\d))[\w.]*")
RESERVED = {"if", "else", "for", "in", "repeat", "while", "next", "break", "function", "TRUE",
            "FALSE", "NULL", "Inf", "NaN", "NA", "NA_integer_", "NA_real_", "NA_complex_",
            "NA_character_", "..."}
PAIRS = {")": "(", "]": "[", "}": "{"}
CLOSERS = {v: k for k, v in PAIRS.items()}
ENVIRONMENT = {
    "skip_on_cran", "skip_on_os", "skip_on_ci", "skip_on_covr", "skip_on_bioc",
    "skip_if_not_installed", "skip_on_github_actions", "skip_on_appveyor",
}
SUMMARIES = {"mean", "sum", "sd", "var", "median", "quantile", "min", "max"}
CALLS = {"set.seed", "p.adjust", "subset", "filter", "skip", "skip_if", "skip_if_not", "expect_equal",
         "na.omit", "complete.cases",
         "write.csv", "write.table", "write.csv2", "saveRDS", "writeLines"} | ENVIRONMENT


class Token(NamedTuple):
    text: str
    start: int
    end: int


def lex(source):
    """Consume each whole string, name or comment before considering any syntax inside it."""
    pos = 0
    while pos < len(source):
        m = TOKEN.match(source, pos)
        if m is None:
            raise SyntaxError("unsupported token")
        start, pos = m.span()
        if m.lastgroup == "space":
            continue
        text = m.group()
        if m.lastgroup == "raw":
            # R closes a raw string with the paired bracket, exact dash run and same quote.
            opening = RAW_OPEN.match(source, start)
            if opening is None:
                raise SyntaxError("malformed raw string opener")
            close = CLOSERS[opening[3]] + opening[2] + opening[1]
            stop = source.find(close, opening.end())
            if stop < 0:
                raise SyntaxError("incomplete raw string")
            pos = stop + len(close)
            text = source[start:pos]
        elif m.lastgroup == "quoted":
            name = text[1:-1]
            # Escaped whitespace remains an opaque identifier. Never
            # decode it into a line break or treat it as a call name.
            if "\\" in re.sub(r"\\[\\\x60nrt]", "", name):
                raise SyntaxError("unsupported escape in quoted name")
            # Operators and punctuation inside quoted names must never become syntax.
            if SIMPLE_NAME.fullmatch(name) and name not in RESERVED:
                text = name
        elif text in ("'", '"', chr(96)):
            raise SyntaxError("incomplete string or quoted name")
        yield Token(text, start, pos)


def tokenize(source):
    tokens, match, stack = [], {}, []
    for token in lex(source):
        s = token.text
        if s in PAIRS.values():
            stack.append(len(tokens))
            if len(stack) > 100:
                raise SyntaxError("nesting limit")
        elif s in PAIRS:
            if not stack or tokens[stack[-1]].text != PAIRS[s]:
                raise SyntaxError("unbalanced group")
            match[stack.pop()] = len(tokens)
        tokens.append(token)
    if stack or tokens and tokens[-1].text in ("<-", "=", "|>", "%>%", ",", "::"):
        raise SyntaxError("partial expression")
    return tokens, match


def arguments(words, start, end, pairs, *, keep_missing=False):
    args, named = [], {}
    i = left = start
    while i <= end:
        if i == end or words[i] == ",":
            value = tuple(words[left:i])
            if len(value) >= 2 and value[1] == "=":
                if value[0] in named:
                    raise SyntaxError("duplicate named argument")
                named[value[0]] = value[2:]
            elif value or (keep_missing and i < end):
                # An omitted positional argument still occupies a formal.
                args.append(value)
            left = i + 1
        i = pairs.get(i, i) + 1
    return args, named


TIME = re.compile(r"(?:^|[._])(?:day|week|month|year|hour|minute|second)s?$", re.I)
OPS = {"<", "<=", ">", ">=", "==", "!="}
CONTINUE = OPS | {"&", "|", "+", "-", "*", "/", "$", "!", "<-", "=", ","}
ADJUST = {"holm", "hochberg", "hommel", "bonferroni", "BH", "BY", "fdr", "none"}


def text_literal(arg):
    if not arg or len(arg) != 1:
        return None
    s = arg[0]
    opening = RAW_OPEN.match(s)
    if opening:
        return s[opening.end():-(2 + len(opening[2]))]
    if s[0] in ("'", '"') and "\\" not in s:
        return s[1:-1]
    return None


def path_arg(arg):
    """Resolve a literal string or all-literal file.path(...) / base::file.path(...) call."""
    direct = text_literal(arg)
    if direct is not None:
        return path_value(direct)
    if not arg:
        return None
    inner = arg[2:] if len(arg) >= 5 and arg[:2] == ("base", "::") else arg
    if len(inner) >= 4 and inner[0] == "file.path" and inner[1] == "(" and inner[-1] == ")":
        body = inner[2:-1]
        if not body:
            return None
        parts = []
        depth = 0
        left = 0
        for idx, tok in enumerate(body):
            if tok in ("(", "[", "{"):
                depth += 1
            elif tok in (")", "]", "}"):
                depth -= 1
            elif tok == "," and depth == 0:
                seg = text_literal(body[left:idx])
                if seg is None:
                    return None
                parts.append(seg)
                left = idx + 1
        last_seg = text_literal(body[left:])
        if last_seg is None or depth != 0:
            return None
        parts.append(last_seg)
        if any(p.startswith(("/", "~", "$")) for p in parts[1:]):
            return None
        return path_value("/".join(parts))
    return None


def seed_policy(args, named):
    fields = ["seed", "kind", "normal.kind", "sample.kind"]
    remaining = [f for f in fields if f not in named]
    if len(args) > len(remaining) or set(named).difference(fields):
        return None
    values = {**named, **dict(zip(remaining, args))}
    seed = values.get("seed")
    if seed == ("NULL",):
        value = "unseeded"
    elif seed and len(seed) == 1:
        value = number(seed[0].removesuffix("L"))
        if value is None or value > 2147483647 or value != value.to_integral_value():
            return None
    else:
        return None
    kinds = []
    for key in fields[1:]:
        item = values.get(key)
        if item is not None and item != ("NULL",):
            label = text_literal(item)
            if label is None:
                return None
            kinds.append((key, label))
    return tuple(kinds), value


def predicate(expr, window=False):
    """Only compare simple expressions. Avoid interpreting arbitrary R functions."""
    window = window or any(TIME.search(w) for w in expr)
    rule = "BSA-14" if window else "BSA-11"
    if not expr or len(expr) > 2048 or expr[-1] in CONTINUE:
        return rule, None
    stack, pairs = [], {}
    for i, w in enumerate(expr):
        if w == "(":
            if i and (expr[i-1][-1].isalnum() or expr[i-1] in (")", "]")):
                return rule, None
            stack.append(i)
        if w == ")":
            if not stack:
                return rule, None
            pairs[stack.pop()] = i
    # Strip only parentheses that enclose the entire expression.
    start, stop = 0, len(expr)
    while pairs.get(start) == stop - 1:
        start, stop = start + 1, stop - 1
    expr = expr[start:stop]
    if not expr or stack:
        return rule, None
    result = []
    for i, w in enumerate(expr):
        if w == "!" and i + 1 < len(expr) and expr[i + 1] == "!":
            return rule, None
        n = number(w.removesuffix("L")) if w[0] in ".0123456789" else None
        if n is not None:
            result.append(n)
        elif w[0] in ("'", '"'):
            result.append(("text", w[1:-1]))
        elif RAW_OPEN.match(w):
            result.append(("text", text_literal((w,))))
        elif w.startswith(chr(96)):
            result.append(("quoted", w))
        elif w in CONTINUE or w in ("(", ")") or re.fullmatch(r"[A-Za-z_.][\w.]*", w):
            result.append(w)
        else:
            return rule, None
    if window:
        if any(w in ("*", "/") or (w in ("+", "-") and i and result[i-1] not in OPS)
               for i, w in enumerate(result)):
            return rule, None
        comparisons = [i for i, w in enumerate(result) if w in OPS]
        for i in comparisons:
            # Limit time comparisons to literal bounds, including negative values.
            left = result[i-1] if i else None
            j = i + 1
            if j < len(result) and result[j] in ("-", "+"):
                j += 1
            if not (isinstance(left, Decimal) or j < len(result) and isinstance(result[j], Decimal)):
                return rule, None
        if not comparisons:
            return rule, None
    return rule, tuple(result)


def expression_end(words, tokens, pairs, source, start):
    i = start
    while i < len(words):
        if words[i] in (";", ",", "}", "]", ")"):
            break
        if (i > start and words[i-1] not in CONTINUE
                and "\n" in source[tokens[i-1].end:tokens[i].start]):
            break
        i = pairs.get(i, i) + 1
    return i


PIPES = {"|>", "%>%"}
JOINS = {"left_join", "right_join", "inner_join", "full_join", "semi_join", "anti_join"}
COUNTS = {"n_distinct", "n", "nrow", "length"}
READERS = {"read_sas": ("haven", "data_file"), "read_xpt": ("haven", "file"),
           "read_parquet": ("arrow", "file")}
PROTECTED_READERS = {
    "read.csv": ("utils", "file"), "read.csv2": ("utils", "file"), "read.delim": ("utils", "file"),
    "readRDS": ("base", "file"), "read_csv": ("readr", "file"), "read_tsv": ("readr", "file"),
}
WRITERS = {
    "write.csv": ("utils", "file", 1), "write.csv2": ("utils", "file", 1),
    "write.table": ("utils", "file", 1), "saveRDS": ("base", "file", 1),
    "writeLines": ("base", "con", 1), "write_csv": ("readr", "file", 1),
    "write_tsv": ("readr", "file", 1), "write_xpt": ("haven", "path", 1),
    "write_parquet": ("arrow", "sink", 1),
}
RELATIONSHIP = {"one-to-one": 3, "one-to-many": 1, "many-to-one": 2, "many-to-many": 0}
CALLS.update(JOINS, COUNTS, READERS, PROTECTED_READERS, WRITERS, SUMMARIES)


def field_name(words, literal=False):
    if len(words) == 1:
        name = words[0]
        if literal:
            return text_literal(words)
        if SIMPLE_NAME.fullmatch(name) and name not in RESERVED and name != ".":
            return name
        if name.startswith(chr(96)):
            return name[1:-1]
    return None


def join_keys(spec):
    """Support explicit equality keys only, including simple left/right mappings."""
    if not spec:
        return None
    single = text_literal(spec)
    if single:
        return frozenset([(single, single)])
    if spec[:2] == ("dplyr", "::"):
        spec = spec[2:]
    if len(spec) < 4 or spec[0] not in ("c", "join_by") or spec[1] != "(" or spec[-1] != ")":
        return None
    literal = spec[0] == "c"
    op = "=" if literal else "=="
    keys = set()
    start = 2
    for i in range(2, len(spec)):
        if spec[i] not in (",", ")"):
            continue
        if spec[i] == ")" and i != len(spec)-1:
            return None
        part = spec[start:i]
        start = i+1
        if len(part) == 3 and part[1] == op:
            left = field_name(part[:1], literal) or field_name(part[:1])
            right = field_name(part[2:], literal)
        else:
            left = right = field_name(part, literal)
        if not left or not right or (left, right) in keys:
            return None
        keys.add((left, right))
    return frozenset(keys) if keys else None


def join_policy(name, spec, relationship):
    keys = join_keys(spec)
    check = 0 if relationship in (None, ("NULL",)) else RELATIONSHIP.get(text_literal(relationship))
    if keys and check is not None:
        return keys, name, check
    return None


def pipe_step_span(words, close_to_open, end_idx):
    if end_idx < 0:
        raise SyntaxError("missing pipe input")
    if words[end_idx] in (")", "]") and end_idx in close_to_open:
        left = close_to_open[end_idx]
        if left > 0 and SIMPLE_NAME.fullmatch(words[left - 1]) and words[left - 1] not in RESERVED:
            left -= 1
            if left >= 2 and words[left - 1] == "::" and SIMPLE_NAME.fullmatch(words[left - 2]):
                left -= 2
    else:
        left = end_idx
    while left >= 2 and words[left - 1] == "$" and SIMPLE_NAME.fullmatch(words[left - 2]):
        left -= 2
    return left, end_idx + 1


def test_titles(source, *, positions=False):
    """Count literal, complete test blocks for cross-suite movement checks."""
    tokens, pairs = tokenize(source)
    w = [t.text for t in tokens]
    breaks = [i for i, c in enumerate(source) if c == "\n"] if positions else []
    for i, name in enumerate(w):
        if name not in ("test_that", "test_with_dir") or w[i+1:i+2] != ["("]:
            continue
        if i and w[i-1] in ({"$", "@", "::", ":::"} | PIPES):
            continue
        if (w[i+3:i+5] == [",", "{"] and text_literal(w[i+2:i+3])
                and pairs.get(i+4) == pairs[i+1]-1):
            title = (name, w[i+2]) if name == "test_with_dir" else (w[i+2],)
            yield (title, bisect_right(breaks, tokens[i+2].start)) if positions else title


def literal_call(step):
    """An opaque, single call with only literal arguments, for layout comparison."""
    if step[:2] == ("base", "::"):
        step = step[2:]
    if (len(step) < 4 or step[1] != "(" or step[-1] != ")" or
            not SIMPLE_NAME.fullmatch(step[0]) or step[0] in RESERVED):
        return False
    i = 2
    labels = set()
    while i < len(step)-1:
        if step[i+1] == "=":
            if not field_name(step[i:i+1]) or step[i] in labels:
                return False
            labels.add(step[i])
            i += 2
        if text_literal(step[i:i+1]) is None and step[i:i+1] not in (("TRUE",), ("FALSE",)):
            return False
        i += 1
        if i == len(step)-1:
            return True
        if step[i] != ",":
            return False
        i += 1
    return False


def pipe_origin(words, close_to_open, pipe_idx):
    imm_start, imm_end = pipe_step_span(words, close_to_open, pipe_idx - 1)
    root_start, root_end = imm_start, imm_end
    while root_start > 0 and words[root_start - 1] in PIPES:
        root_start, root_end = pipe_step_span(words, close_to_open, root_start - 2)
    return imm_start, imm_end, root_start, root_end


def distinct_step_columns(words, start, end, pairs):
    idx = start + 2 if end - start >= 4 and words[start + 1] == "::" and words[start] == "dplyr" else start
    if idx != start and words[start] != "dplyr":
        return None
    if idx + 1 >= end or words[idx] != "distinct" or words[idx + 1] != "(" or pairs.get(idx + 1) != end - 1:
        return None
    args, named = arguments(words, idx + 2, end - 1, pairs)
    if set(named) - {".keep_all"}:
        return None
    if ".keep_all" in named and named[".keep_all"] not in (("TRUE",), ("FALSE",)):
        return None
    if not args:
        return None
    cols = []
    for a in args:
        if len(a) == 3 and a[1] == "$" and field_name(a[:1]) and field_name(a[2:]):
            cols.append(a)
        elif field_name(a):
            cols.append(a)
        else:
            return None
    return ("unique", frozenset(cols), False)


def count_policy(name, args, named, prior_distinct=None):
    if name == "n":
        return ("rows",) if not args and not named else None
    if name == "nrow":
        valid = (len(args) == 1 and not named) or (not args and set(named) == {"x"})
        if not valid:
            return None
        return prior_distinct if prior_distinct is not None else ("rows",)
    if name == "length":
        if len(args) != 1 or named:
            return None
        inner = args[0]
        if inner[:2] == ("base", "::"):
            inner = inner[2:]
        if len(inner) >= 4 and inner[0] == "unique" and inner[1] == "(" and inner[-1] == ")":
            target = inner[2:-1]
            if (len(target) == 3 and target[1] == "$" and field_name(target[:1]) and field_name(target[2:])) or field_name(target):
                return ("unique", frozenset([target]), False)
            return None
        if (len(inner) == 3 and inner[1] == "$" and field_name(inner[:1]) and field_name(inner[2:])) or field_name(inner):
            return ("rows",)
        return None
    flag = {None: False, ("TRUE",): True, ("FALSE",): False}.get(named.get("na.rm"))
    if flag is None or not args or set(named) - {"na.rm"}:
        return None
    columns = []
    for a in args:
        if len(a) == 3 and a[1] == "$" and field_name(a[:1]) and field_name(a[2:]):
            columns.append(a)
        elif field_name(a):
            columns.append(a)
        else:
            return None
    return ("unique", frozenset(columns), flag)


def extract(source, first, filters, windows, preset=None, denominators=("denom", "denominator")):
    tokens, pairs = tokenize(source)
    close_to_open = {close_idx: open_idx for open_idx, close_idx in pairs.items()}
    words = [t.text for t in tokens]
    breaks = [i for i, c in enumerate(source) if c == "\n"]
    from .survival import findings
    facts = findings(source, first, tokens, words, pairs, breaks)
    blocks = []
    enclosing = []

    def guard_end(start):
        # A simple unbraced arm ends at its operand or call. A fixed token
        # allowance could absorb an unrelated skip on the following line.
        head = start+2 if words[start+1:start+2] == ["::"] else start
        if words[head+1:head+2] == ["("]:
            return pairs[head+1]
        return pairs.get(start, head)

    for i, name in enumerate(words[:-1]):
        while enclosing and enclosing[-1][0] <= i:
            enclosing.pop()
        if i in pairs:
            enclosing.append((pairs[i], name))
        if (name in filters or name in windows or is_filter_name(name)) and words[i+1] in ("<-", "="):
            if (i and words[i-1] in ("$", "@", "::")) or (enclosing and enclosing[-1][1] != "{"):
                continue
            stop = expression_end(words, tokens, pairs, source, i+2)
            rule, value = predicate(words[i+2:stop], name in windows)
            scope = tuple(desc for end, desc in blocks if end > i and desc is not None)
            facts.append(Fact(rule, (scope, name), value, first + bisect_right(breaks, tokens[i].start),
                              first + bisect_right(breaks, tokens[stop-1].start)))
            continue
        if name == "else":
            blocks = [(stop, desc) for stop, desc in blocks if stop >= i]
            blocks.append((guard_end(i+1), None))
            continue
        if words[i+1] != "(":
            continue
        end = pairs[i+1]
        if name not in CALLS and name not in ("test_that", "test_with_dir", "if"):
            continue
        prev = words[i-1] if i else ""
        if prev in ("$", "@", ":::"):
            continue
        package = words[i-2] if prev == "::" and i >= 2 else ""
        args, named = arguments(words, i+2, end, pairs, keep_missing=name in SUMMARIES)
        call_start = i-2 if package else i
        expression_start = call_start
        chain_start = call_start
        prior_distinct = None
        piped = call_start > 0 and words[call_start-1] in PIPES
        if piped and (name in JOINS or name in READERS or name in PROTECTED_READERS
                      or name in COUNTS or name in SUMMARIES or name in ("na.omit", "complete.cases", "filter", "subset")):
            imm_start, imm_end, root_start, root_end = pipe_origin(words, close_to_open, call_start - 1)
            expression_start = imm_start
            chain_start = root_start
            if name == "nrow":
                prior_distinct = distinct_step_columns(words, imm_start, imm_end, pairs)
            source_arg = tuple(words[root_start:root_end])
            if words[call_start-1] == "%>%" and args and args[0] == (".",):
                args = args[1:]
            args.insert(0, source_arg)
        blocks = [(stop, desc) for stop, desc in blocks if stop >= i]
        if name == "test_with_dir":
            # A plain, literal-titled directory test provides a lexical
            # boundary. Its title must not collide with test_that titles.
            if (not package and not piped and len(args) == 2 and not named
                    and text_literal(args[0]) and words[i+3:i+5] == [",", "{"]
                    and pairs.get(i+4) == end-1):
                blocks.append((end, (name, args[0][0])))
            continue
        if name == "test_that":
            blocks.append((end, args[0] if args else ()))
            continue
        if name == "if":
            body = end + 1
            if body < len(words):
                blocks.append((guard_end(body), None))
            continue
        scope = tuple(desc for stop, desc in blocks if stop > i and desc is not None)
        guarded = any(stop >= i and desc is None for stop, desc in blocks)
        def get(label, pos=None):
            if label in named:
                return named[label]
            return args[pos] if pos is not None and pos < len(args) else None

        def add(rule, key, value):
            # A literal or counted column on the left of a pipe can be the only changed line.
            anchor = expression_start if piped and (name in READERS or name in PROTECTED_READERS or name in COUNTS) else i
            begin = first + bisect_right(breaks, tokens[anchor].start)
            last = first + bisect_right(breaks, tokens[end].start)
            line = signature = None
            if rule == "BSA-09" and value is None and piped:
                line = first + bisect_right(breaks, tokens[i].start)
                # Never evaluate the path. Only a directly piped source
                # can qualify for layout matching at an untouched reader.
                if root_start == imm_start and literal_call(source_arg):
                    signature = (*source_arg, words[call_start-1])
            facts.append(Fact(rule, (scope, *key), value, begin, last, line, signature))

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
        elif name == "set.seed" and package in ("", "base"):
            add("BSA-07", (), None if guarded else seed_policy(args, named))
        elif name == "p.adjust" and package in ("", "stats"):
            p_values = get("p", 0)
            method = text_literal(get("method", 0 if "p" in named else 1))
            value = "BH" if method == "fdr" else method
            add("BSA-16", (p_values,), value if p_values and method in ADJUST else None)
        elif name in READERS and preset == "cdisc":
            expected, label = READERS[name]
            if package in ("", expected):
                path = path_arg(get(label, 0))
                add("BSA-09", (), (name, path) if path else None)
        elif name in PROTECTED_READERS:
            expected, label = PROTECTED_READERS[name]
            if package in ("", expected):
                add("BSA-09", (), path_arg(get(label, 0)))
        elif name in JOINS and package in ("", "dplyr"):
            positional = iter(args)
            left = named["x"] if "x" in named else next(positional, None)
            right = named["y"] if "y" in named else next(positional, None)
            spec = named["by"] if "by" in named else next(positional, None)
            value = join_policy(name, spec, named.get("relationship"))
            if not left or not right or any(t in (".", "_", "...") for t in (*left, *right)):
                value = None
            add("BSA-13", (left, right), value)
        elif name in COUNTS and package in ("", "base" if name in ("nrow", "length") else "dplyr"):
            assigned = chain_start >= 2 and words[chain_start-1] in ("<-", "=")
            label = words[chain_start-2] if assigned else ""
            if name == "length":
                if label in denominators or is_denominator_name(label):
                    add("BSA-12", (label,), count_policy(name, args, named))
            elif name != "nrow" or label in denominators or is_denominator_name(label):
                add("BSA-12", (label,), count_policy(name, args, named, prior_distinct))
        elif (name == "subset" and package in ("", "base")) or (
                name == "filter" and (package == "dplyr" or piped and not package)):
            label = "x" if name == "subset" else ".data"
            obj = get(label, 0)
            conditions = args[0 if label in named else 1:]
            if name == "subset":
                cond = named.get("subset", conditions[0] if conditions else ())
            else:
                cond = []
                for part in conditions:
                    if cond:
                        cond.append("&")
                    cond.extend(part)
                if set(named) - {label}:
                    cond = []
            rule, value = predicate(cond or ())
            add(rule, (name, obj), value if obj else None)
        elif name in SUMMARIES and package in ("", "base", "stats"):
            obj = get("x", 0)
            # Exact names bind before positional arguments. In the
            # Summary group, na.rm follows ... and must be named.
            flag = named.get("na.rm")
            if flag is None and name not in ("sum", "min", "max"):
                preceding = {"mean": "trim", "quantile": "probs", "var": "y"}.get(name)
                pos = int("x" not in named) + int(bool(preceding) and preceding not in named)
                flag = get("na.rm", pos)
                if preceding and any(preceding.startswith(k) and k != preceding for k in named):
                    flag = ()
            value = {None: False, ("FALSE",): False, ("TRUE",): True}.get(flag)
            if not obj or "..." in words[i+2:end] or any(k.startswith("na.") and k != "na.rm" for k in named):
                value = None
            add("BSA-05", (name, obj), value)
        elif name in ("na.omit", "complete.cases") and package in ("", "stats"):
            obj = get("object" if name == "na.omit" else None, 0)
            add("BSA-05", (name, obj), True if obj else None)
        elif name in WRITERS:
            allowed, arg_name, pos = WRITERS[name]
            if package and package != allowed:
                continue
            dest = get(arg_name, pos)
            value = path_arg(dest)
            add("BSA-10", (name,), value)
    return facts
