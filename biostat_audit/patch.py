"""Read bounded unified text diffs. Paths are labels, never opened."""
from dataclasses import dataclass
import re

LIMIT = 2_000_000
HEADER = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$')


class InvalidDiff(ValueError):
    pass


@dataclass
class Hunk:
    file_id: int
    language: str
    old_start: int
    new_start: int
    old: str
    new: str
    removed: set
    added: set


def filename(header):
    name = header[4:].split('\t')[0]
    if not name or name.startswith('"') or any(ord(c) < 32 for c in name):
        raise InvalidDiff("Unsupported filename encoding")
    return name


def parse(raw):
    if not raw or len(raw) > LIMIT or b'\0' in raw:
        raise InvalidDiff("Empty, binary or oversized diff")
    lines = raw.decode("utf-8-sig").replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    if len(lines) > 50000 or any(len(s) > 32000 or '\r' in s for s in lines):
        raise InvalidDiff("Unsupported line format or size")
    files = i = 0
    while i < len(lines):
        if lines[i].startswith("diff --git "):
            i += 1
            while i < len(lines) and lines[i].startswith((
                "index ", "old mode ", "new mode ", "new file mode ",
                "deleted file mode ", "similarity index ", "rename from ", "rename to "
            )):
                i += 1
        if i + 1 >= len(lines) or not lines[i].startswith("--- ") or not lines[i+1].startswith("+++ "):
            raise InvalidDiff("Expected unified file headers with text hunks")
        original, target = filename(lines[i]), filename(lines[i+1])
        files += 1
        if original == target == "/dev/null" or files > 500:
            raise InvalidDiff("Invalid file pair or too many files")
        def language(name):
            return name.rpartition(".")[2].lower() if "." in name else ""
        lang = language(original if target == "/dev/null" else target)
        if "/dev/null" not in (original, target) and language(original) != lang:
            lang = "cross-language"
        i += 2
        count = 0
        prior_old = prior_new = 0
        while i < len(lines) and lines[i].startswith("@@"):
            match = HEADER.match(lines[i])
            if not match:
                raise InvalidDiff("Malformed hunk header")
            a, n, b, m = (int(v) if v is not None else 1 for v in match.groups())
            if (a == 0 and n) or (b == 0 and m) or a < prior_old or b < prior_new:
                raise InvalidDiff("Invalid or overlapping hunk range")
            if (original == "/dev/null" and n) or (target == "/dev/null" and m):
                raise InvalidDiff("Inconsistent file lifecycle")
            prior_old, prior_new = a+n, b+m
            count += 1
            i += 1
            left, right, minus, plus = [], [], set(), set()
            while len(left) < n or len(right) < m:
                if i >= len(lines) or lines[i][:1] not in (" ", "+", "-"):
                    raise InvalidDiff("Truncated or invalid hunk")
                op, text = lines[i][0], lines[i][1:]
                i += 1
                if op == "-":
                    minus.add(a + len(left))
                if op == "+":
                    plus.add(b + len(right))
                if op != "+":
                    left.append(text)
                if op != "-":
                    right.append(text)
                if i < len(lines) and lines[i] == "\\ No newline at end of file":
                    i += 1
            if len(left) != n or len(right) != m or not (minus or plus):
                raise InvalidDiff("Hunk count mismatch or missing changes")
            yield Hunk(files, lang, a, b, "\n".join(left), "\n".join(right), minus, plus)
        if not count:
            raise InvalidDiff("File has no text hunks")
