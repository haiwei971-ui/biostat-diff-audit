"""Recognize paired R fragment boundaries using tokens from the patch alone.

The scanner leaves any omitted callee unknown. Compare both sides before
supplying neutral grouping delimiters to the regular rule extractors.
"""
import re
from dataclasses import dataclass
from typing import Callable

from . import r_rules as r

QUALIFIERS = {"test_that": "testthat", "expect_silent": "testthat",
              "coxph": "survival", "survfit": "survival", "survreg": "survival"}


def delimiters(tokens):
    """Return unmatched closers, remaining openers and matched closing indices."""
    missing, stack, matched = [], [], {}
    for i, token in enumerate(tokens):
        if token.text in r.CLOSERS:
            stack.append(i)
        elif token.text in r.PAIRS:
            if not stack:
                missing.append(i)
            else:
                opening = stack.pop()
                if tokens[opening].text != r.PAIRS[token.text]:
                    raise SyntaxError("crossed R delimiters")
                matched[i] = opening
        if len(stack) > 100 or len(missing) > 100:
            raise SyntaxError("nesting limit")
    return missing, stack, matched


def require(condition):
    if not condition:
        raise SyntaxError("unsupported R fragment boundary")


@dataclass
class Side:
    source: str
    tokens: list[r.Token]
    start: int
    stop: int
    changed: Callable[[r.Token], bool]
    anchor: Callable[[r.Token], tuple]
    missing: list[int]
    stack: list[int]
    matched: dict[int, int]
    open_pipe: int | None

    def __post_init__(self):
        self.words = [t.text for t in self.tokens]
        self.pairs = {op: end for end, op in self.matched.items()}
        self.left = "".join(self.words[i] for i in self.missing)
        self.right = "".join(self.words[i] for i in self.stack)

    def boundary_line(self, first):
        """Locate the function edge that moved, even after a long comment block."""
        i = self.missing[-1] if self.left else self.stack[0]
        return first + self.source.count("\n", 0, self.tokens[i].start)

    def anchors(self, indices):
        return tuple(self.anchor(self.tokens[i]) for i in indices)

    def leading(self, indices):
        require(all(self.tokens[i].end <= self.start for i in indices))
        return self.anchors(indices)

    def trailing(self, indices):
        require(all(self.tokens[i].start >= self.stop for i in indices))
        return self.anchors(indices)

    def line(self, i):
        """Full physical line, trimmed only at the ends."""
        t = self.tokens[i]
        begin = self.source.rfind("\n", 0, t.start) + 1
        end = self.source.find("\n", t.end)
        return self.source[begin:end if end >= 0 else None].strip()

    def plain(self):
        """Cropped calls must end before or start after the edits in this plan."""
        require(self.open_pipe is None)
        anchors = self.anchors(self.missing + self.stack)
        for i in self.missing:
            require(self.words[i] == "}" or self.tokens[i].start < self.start)
        for i in self.stack:
            if self.tokens[i].start >= self.stop:
                continue
            # Only a recognizable block may enclose edits.
            prev = self.words[i-1] if i else ""
            opening = self.matched.get(i-1, 0)
            keyword = self.words[opening-1] if opening else ""
            require(self.words[i] == "{" and (
                prev in ("else", "repeat") or keyword in ("function", "if", "for", "while")))
        return anchors

    def fields(self, first, end, *, formal=False):
        """Validate a visible comma-separated list and return intact field anchors."""
        names, fixed = set(), []
        start = i = first
        while i <= end:
            if i != end and self.words[i] != ",":
                require(self.words[i] not in (";", ")", "]", "}"))
                if self.words[i] == "=":
                    require(i == start+1)
                if i > start and "\n" in self.source[self.tokens[i-1].end:self.tokens[i].start]:
                    require(self.words[i-1] in r.CONTINUE | r.PIPES | {"::", "~", "^", ":"})
                i = self.pairs.get(i, i) + 1
                continue
            part = self.words[start:i]
            require(part and part[-1] not in r.CONTINUE | r.PIPES | {"::", ":::", "~", "^", ":"})
            if len(part) > 1 and part[1] == "=":
                name = r.field_name(part[:1])
                require(name and name not in names and len(part) > 2)
                names.add(name)
            elif formal:
                name = r.field_name(part) or ("..." if part == ["..."] else None)
                require(name and name not in names)
                names.add(name)
            if not any(self.changed(t) for t in self.tokens[start:i]):
                fixed.append(self.anchor(self.tokens[start]))
            start = i = i + 1
        require(i == end + 1)
        return tuple(fixed)

    def formals(self):
        """The end of a parameter list followed immediately by its function body."""
        require(self.left == ")" and self.right.startswith("{"))
        end = self.missing[0]
        require(self.stack[0] == end + 1 and self.tokens[end].start >= self.start)
        fixed = self.fields(0, end, formal=True)
        require(len(fixed) >= 2)
        return fixed, self.trailing(self.stack[1:])

    def arguments(self):
        """A cropped call may expose inner arguments and the tail of an outer list."""
        require(re.fullmatch(r"\)+\}*", self.left))
        first = self.missing[0]
        fixed = self.fields(0, first)
        require(len(fixed) >= 2)
        prior = first
        for i in self.missing[1:]:
            if i > prior + 1:
                require(self.words[i] == ")" and self.words[prior+1] == ",")
                self.fields(prior + 2, i)
            prior = i
        require(self.tokens[prior].start >= self.stop)
        return fixed, self.anchors(self.missing), self.trailing(self.stack)

    def namespace(self):
        """Only a known optional package qualifier can differ on cropped openers."""
        common = self.leading(self.missing)
        openings = []
        for i in self.stack:
            t = self.tokens[i]
            if t.start >= self.stop:
                break
            if t.text == "{":
                require(openings and self.words[i-4:i-2] == ["test_that", "("])
                continue
            require(t.text == "(" and i > 0 and self.changed(t))
            name = self.words[i-1]
            require(name in QUALIFIERS)
            row = [tok.text for tok in r.lex(self.line(i))]
            if len(row) > 2 and row[1] in ("<-", "=") and r.field_name(row[:1]):
                target, row = row[:2], row[2:]
            else:
                target = []
            qualified = row[:2] == [QUALIFIERS[name], "::"]
            if qualified:
                row = row[2:]
            if name == "test_that":
                require(len(row) == 5 and row[:2] == [name, "("] and row[3:] == [",", "{"]
                        and r.text_literal((row[2],)) is not None and i+3 in self.stack)
            else:
                require(row == [name, "("])
            openings.append((target + row, qualified))
        require(openings)
        # Only the unchanged suffix may supply arguments to the last open call.
        last = max(k for k in self.stack if self.tokens[k].start < self.stop)
        require(self.words[last] == "(" and last + 1 < len(self.tokens)
                and self.tokens[last+1].start >= self.stop)
        tail = self.trailing([k for k in self.stack if k > last])
        rows, qualifiers = zip(*openings)
        return (common, rows, tail), qualifiers

    def tail_pipe(self):
        """A pipe-only edit between a closed call and a shared, cropped verb."""
        i = self.open_pipe
        if i is None:
            return None
        require(i > 0 and i-1 in self.matched and self.words[i-1] == ")"
                and self.line(i).split() == [")", self.words[i]])
        require(self.stack[2:] == [i+2] and self.words[i+2] == "("
                and r.field_name(self.words[i+1:i+2]) and self.tokens[i+1].start >= self.stop)
        end = len(self.words) - (self.words[-1] == ",")
        require(len(self.fields(i+3, end)) >= 2)
        return self.words[i]

    def tests(self):
        """An unchanged close and the next literal test header identify the boundary."""
        require(self.left in ("})", ")})") and self.right.startswith("({"))
        close, end = self.missing[-2:]
        require(close + 1 == end and self.line(close) == "})" and self.line(end) == "})")
        header = end + 1
        if self.words[header:header+2] == ["testthat", "::"]:
            header += 2
        require(self.words[header:header+2] == ["test_that", "("] and header+4 < len(self.words)
                and r.text_literal((self.words[header+2],)) is not None
                and self.words[header+3:header+5] == [",", "{"])
        op, brace = self.stack[:2]
        require(op > end and brace == op+3 and self.words[op-1] == "test_that"
                and r.text_literal((self.words[op+1],)) is not None and self.words[op+2] == ",")
        pipe = None
        if len(self.missing) == 3:
            first = self.missing[0]
            if self.tokens[first].start >= self.start:
                require(first > 0 and self.changed(self.tokens[first]) and self.tokens[first-1].end <= self.start
                        and len(self.fields(0, first)) >= 2)
                pipe = self.words[first+1]
                require(pipe in r.PIPES and self.line(first).split() == [")", pipe])
                require(first+3 in self.pairs and self.words[first+3] == "("
                        and self.pairs[first+3] < close and r.field_name(self.words[first+2:first+3]))
                self.anchors(range(first+2, self.pairs[first+3]+1))
            else:
                self.leading([first])
        return (self.anchors([close, end, *range(header, header+5), *range(op-1, brace+1)]),
                self.trailing(self.stack[2:]), pipe, self.tail_pipe())

    def functions(self, start):
        """Consume complete named function definitions until the end or a cropped body."""
        names = []
        i = start
        while i < len(self.words):
            require(r.field_name(self.words[i:i+1]) and self.words[i+1:i+4] == ["<-", "function", "("]
                    and self.tokens[i].start == self.source.rfind("\n", 0, self.tokens[i].start) + 1)
            names.append(self.words[i])
            end = self.pairs.get(i+3)
            require(end is not None and self.words[end+1:end+2] == ["{"])
            if end > i+4:
                self.fields(i+4, end, formal=True)
            body = end + 1
            if body not in self.pairs:
                require(self.stack and self.stack[0] == body)
                break
            i = self.pairs[body] + 1
        return names

    def split(self):
        """A function split can move one boundary from shared to edited code."""
        if not self.left:
            require(self.right.startswith("{") and self.changed(self.tokens[self.stack[0]]))
            names = self.functions(0)
            require(names and self.stack[1:])
            return (names[0], self.anchors(range(4)), self.trailing(self.stack[1:])), len(names)
        require(self.left.endswith("}") and not self.right)
        end = self.missing[-1]
        require(self.line(end) == "}" and self.line(-1) == "}" and self.words[-1] == "}")
        names = self.functions(end+1)
        require(bool(names) == self.changed(self.tokens[end]))
        return (self.leading(self.missing[:-1]), self.anchor(self.tokens[-1])), len(names)


def complete_functions(source, tokens, pairs):
    """Validate a balanced sequence of complete top-level named functions."""
    def no_anchor(token):
        raise SyntaxError("no shared anchor")

    if not tokens:
        raise SyntaxError("missing function")
    side = Side(source, tokens, 0, len(source), lambda token: True, no_anchor,
                [], [], {end: start for start, end in pairs.items()}, None)
    return side.functions(0)


def recognize(a, b):
    """Return a recovery method and optional semantic uncertainty, never source data."""
    require((a.left, a.right) == (b.left, b.right))
    try:
        if a.plain() == b.plain():
            return "r-context-edges", None
    except SyntaxError:
        # A delimiter may be on an edited line. Check the surrounding grammar.
        pass

    if a.left.endswith("})") and a.right.startswith("({") and a.tokens[a.missing[-1]].start >= a.start:
        x, y = a.tests(), b.tests()
        require(x[:2] == y[:2])
        for before, after in zip(x[2:], y[2:], strict=True):
            require({before, after} in ({None}, r.PIPES))
        return "r-test-sequence", None
    require(a.open_pipe is None and b.open_pipe is None)
    if a.left == ")" and a.right.startswith("{") and a.stack[0] == a.missing[0] + 1:
        require(a.formals() == b.formals())
        return "r-formals", None
    if a.right.startswith("(") and a.tokens[a.stack[0]].start < a.stop:
        left, old = a.namespace()
        right, new = b.namespace()
        require(left == right and all(i != j for i, j in zip(old, new, strict=True)))
        return "r-namespace", None
    edited_close = a.left.endswith("}") and not a.right and (
        a.changed(a.tokens[a.missing[-1]]) or b.changed(b.tokens[b.missing[-1]]))
    if not a.left or edited_close:
        x, y = a.split(), b.split()
        require(x[0] == y[0] and x[1] != y[1])
        return "r-function-split", "Function boundaries changed across fragments"
    require(a.arguments() == b.arguments())
    changed = a.words != b.words
    return "r-arguments", "Argument list changed with enclosing call outside this hunk" if changed else None
