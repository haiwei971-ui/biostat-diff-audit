"""Read bounded unified text diffs. Paths are labels, never opened."""
from dataclasses import dataclass
import re

LIMIT = 2_000_000
LINE_LIMIT = 50_000
HEADER = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$', re.ASCII)
GIT_META = (
    "index ", "old mode ", "new mode ", "new file mode ",
    "deleted file mode ", "similarity index ", "dissimilarity index ",
    "rename from ", "rename to ", "copy from ", "copy to ",
)
GIT_QUOTED_PAIR = re.compile(r'^"(?:\\.|[^"\\])*" "(?:\\.|[^"\\])*"$')
ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


class InvalidDiff(ValueError):
    pass


class OverlappingHunks(InvalidDiff):
    """Git function expansion can repeat context. Never consume overlapping ranges."""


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
    label: str = ""
    heading: str = ""


def unquote(raw):
    if not raw.startswith('"'):
        return raw
    if len(raw) < 2 or not raw.endswith('"'):
        raise InvalidDiff("Unsupported filename encoding")
    body = raw[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        ch = body[i]
        if ch != "\\":
            out.extend(ch.encode("utf-8"))
            i += 1
            continue
        i += 1
        if i >= len(body):
            raise InvalidDiff("Unsupported filename encoding")
        esc = body[i]
        if esc in "01234567":
            octal = body[i:i+3]
            if len(octal) != 3 or any(c not in "01234567" for c in octal):
                raise InvalidDiff("Unsupported filename encoding")
            if int(octal, 8) > 255:
                raise InvalidDiff("Unsupported filename encoding")
            out.append(int(octal, 8))
            i += 3
        elif esc in ESCAPES:
            out.append(ESCAPES[esc])
            i += 1
        else:
            raise InvalidDiff("Unsupported filename encoding")
    try:
        decoded = out.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidDiff("Unsupported filename encoding") from exc
    return decoded


def filename(header):
    body = header[4:]
    if body.startswith('"'):
        end = 1
        while end < len(body):
            if body[end] == "\\":
                end += 2
                continue
            if body[end] == '"':
                break
            end += 1
        if end >= len(body):
            raise InvalidDiff("Unsupported filename encoding")
        rest = body[end+1:]
        if rest and not rest.startswith("\t"):
            raise InvalidDiff("Unsupported filename encoding")
        name = unquote(body[:end+1])
    else:
        name = body.split('\t')[0]
    return valid_label(name)


def valid_label(name):
    if not name or not name.isprintable():
        raise InvalidDiff("Unsupported filename encoding")
    return name


def clean_label(original, target):
    chosen = original if target == "/dev/null" else target
    for prefix in ("b/", "a/"):
        if chosen.startswith(prefix):
            return chosen[2:]
    return chosen


def git_header_label(line):
    tail = line[len("diff --git "):]
    if GIT_QUOTED_PAIR.match(tail):
        # Extract the destination quoted token.
        i = 1
        while i < len(tail):
            if tail[i] == "\\":
                i += 2
                continue
            if tail[i] == '"':
                break
            i += 1
        dst = unquote(tail[i+2:])
    else:
        mid = len(tail) // 2
        if tail.startswith("a/") and tail[mid:mid+3] == " b/":
            dst = tail[mid+1:]
        else:
            parts = tail.split(" b/", 1)
            dst = "b/" + parts[1] if len(parts) == 2 else tail
    return valid_label(dst[2:] if dst.startswith("b/") else dst)


def consume_binary_patch(lines, i):
    i += 1
    while i < len(lines):
        line = lines[i]
        if line.startswith(("diff --git ", "--- ")):
            break
        i += 1
    return i


def parse(raw):
    if not raw or len(raw) > LIMIT or b'\0' in raw:
        raise InvalidDiff("Empty, binary or oversized diff")
    lines = raw.decode("utf-8-sig").replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    if not lines:
        raise InvalidDiff("Empty diff")
    if len(lines) > LINE_LIMIT or any(len(s) > 32000 or '\r' in s for s in lines):
        raise InvalidDiff("Unsupported line format or size")
    files = i = 0
    while i < len(lines):
        git_section = False
        meta_label = ""
        if lines[i].startswith("diff --git "):
            git_section = True
            meta_label = git_header_label(lines[i])
            i += 1
            while i < len(lines) and lines[i].startswith(GIT_META):
                if lines[i].startswith(("rename to ", "copy to ")):
                    meta_label = valid_label(unquote(lines[i].split(" ", 2)[2]))
                i += 1
            if i >= len(lines) or lines[i].startswith("diff --git "):
                files += 1
                if files > 500:
                    raise InvalidDiff("Invalid file pair or too many files")
                yield Hunk(files, "non-text", 0, 0, "", "", set(), set(), meta_label)
                continue
            if lines[i].startswith("Binary files ") and lines[i].endswith(" differ"):
                files += 1
                if files > 500:
                    raise InvalidDiff("Invalid file pair or too many files")
                i += 1
                yield Hunk(files, "non-text", 0, 0, "", "", set(), set(), meta_label)
                continue
            if lines[i] == "GIT binary patch":
                files += 1
                if files > 500:
                    raise InvalidDiff("Invalid file pair or too many files")
                i = consume_binary_patch(lines, i)
                yield Hunk(files, "non-text", 0, 0, "", "", set(), set(), meta_label)
                continue
        if i + 1 >= len(lines) or not lines[i].startswith("--- ") or not lines[i+1].startswith("+++ "):
            raise InvalidDiff("Expected unified file headers with text hunks")
        original, target = filename(lines[i]), filename(lines[i+1])
        files += 1
        if original == target == "/dev/null" or files > 500:
            raise InvalidDiff("Invalid file pair or too many files")
        label = valid_label(clean_label(original, target))
        def language(name):
            return name.rpartition(".")[2].lower() if "." in name else ""
        lang = language(original if target == "/dev/null" else target)
        if "/dev/null" not in (original, target) and language(original) != lang:
            lang = "cross-language"
        i += 2
        if git_section and i < len(lines) and lines[i].startswith("Binary files ") and lines[i].endswith(" differ"):
            i += 1
            yield Hunk(files, "non-text", 0, 0, "", "", set(), set(), label)
            continue
        if git_section and i < len(lines) and lines[i] == "GIT binary patch":
            i = consume_binary_patch(lines, i)
            yield Hunk(files, "non-text", 0, 0, "", "", set(), set(), label)
            continue
        count = 0
        prior_old = prior_new = 0
        while i < len(lines) and lines[i].startswith("@@"):
            match = HEADER.match(lines[i])
            if not match:
                raise InvalidDiff("Malformed hunk header")
            heading = lines[i].partition(" @@")[2].strip()
            if any(v and len(v) > 10 for v in match.groups()):
                raise InvalidDiff("Hunk coordinates out of range")
            a, n, b, m = (int(v) if v is not None else 1 for v in match.groups())
            if max(a + max(n-1, 0), b + max(m-1, 0)) > 2_147_483_647:
                raise InvalidDiff("Hunk coordinates out of range")
            if (a == 0 and n) or (b == 0 and m):
                raise InvalidDiff("Invalid or overlapping hunk range")
            if a < prior_old or b < prior_new:
                raise OverlappingHunks("Invalid or overlapping hunk range")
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
            yield Hunk(files, lang, a, b, "\n".join(left), "\n".join(right), minus, plus, label, heading)
        if not count:
            raise InvalidDiff("File has no text hunks")
