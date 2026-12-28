"""Check the shared diff context and locate gaps without executing reviewed code."""
import ast
import re
import warnings

from . import r_rules as r


def sides(h):
    """Keep one empty context line distinct from a zero-length side."""
    old = h.old.split("\n") if h.old or h.removed else []
    new = h.new.split("\n") if h.new or h.added else []
    if not old and len(new) > len(h.added):
        old = [""]
    if not new and len(old) > len(h.removed):
        new = [""]
    return old, new


def compatible(primary, whole):
    """Compare every visible line at its original coordinate, on both sides."""
    full = {}
    for h in whole:
        old, new = sides(h)
        if (h.file_id in full or h.old_start != int(bool(old)) or h.new_start != int(bool(new))):
            return False
        full[h.file_id] = (h.language, old, new)
    if set(full) != {h.file_id for h in primary}:
        return False
    shift = {}
    for h in primary:
        language, prior, target = full[h.file_id]
        if h.language != language:
            return False
        old, new = sides(h)
        # Empty sides use the line *before* the insertion or deletion.
        # Check both cursors even when there is no text on one side.
        delta = h.new_start - int(bool(new)) - (h.old_start - int(bool(old)))
        if delta != shift.get(h.file_id, 0):
            return False
        shift[h.file_id] = delta + len(h.added) - len(h.removed)
        for start, visible, complete in ((h.old_start, old, prior), (h.new_start, new, target)):
            offset = start - int(bool(visible))
            if offset < 0 or offset > len(complete) or visible != complete[offset:offset+len(visible)]:
                return False
    return True


INFIX = re.compile(r"%[\w.<>!+*/=|?&^-]*%")


def r_groups(source):
    """Report the first delimiter contradiction or last unclosed group, never R validity."""
    stack = []
    line, pos, skip = 1, 0, 0
    for token in r.lex(source):
        if token.start < skip:
            continue
        word = token.text
        if word == "%":  # Unknown infix operators can contain punctuation.
            operator = INFIX.match(source, token.start)
            if operator is None:
                return dict(state="unknown")
            skip = operator.end()
            continue
        line += source.count("\n", pos, token.start)
        pos = token.start
        if word in r.CLOSERS:
            if len(stack) >= 100:
                return dict(state="unknown")
            stack.append((word, line))
        elif word in r.PAIRS:
            if not stack:
                return dict(state="extra_close", line=line)
            opening, first = stack.pop()
            if opening != r.PAIRS[word]:
                return dict(state="crossed", line=line, opening_line=first)
    if stack:
        return dict(state="unclosed", line=stack[-1][1])
    return dict(state="balanced")


def endpoint(language, source):
    try:
        if language == "r":
            return r_groups(source)
        if language == "py":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    ast.parse(source)
                except SyntaxError as exc:
                    return dict(state="syntax_error", line=exc.lineno)
            return dict(state="ast_parsed")
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        pass
    return dict(state="unknown")


def inspect(h):
    if h.language not in ("r", "py"):
        return dict(direction="unsupported")
    base, head = endpoint(h.language, h.old), endpoint(h.language, h.new)
    states = base["state"], head["state"]
    problem = {"extra_close", "crossed", "unclosed", "syntax_error"}
    if "unknown" in states or not problem.intersection(states):
        direction = "undetermined"
    elif all(state in problem for state in states):
        direction = "both"
    else:
        direction = "base_only" if states[0] in problem else "head_only"
    return dict(direction=direction, base=base, head=head)


def gap_index(hunks, missing, observations, endpoints):
    """Link each skipped hunk to all its coverage rows, including merged whole-file hunks."""
    rows = []
    for i, refs in missing.items():
        h = hunks[i-1]
        old, new = sides(h)
        details = endpoints.get(h.file_id, dict(direction="patch_only"))
        anchors = []
        for ref in refs:
            row = observations[ref-1]
            if (row["rule"] != "coverage" or row["status"] != "needs_context"
                    or (row["file_index"] != h.file_id
                        and h.file_id not in row.get("file_indices", []))):
                raise ValueError("Invalid coverage link")
            anchors.append(dict(observation=ref, old_line=row["old_line"], new_line=row["new_line"]))
        rows.append(dict(file_index=h.file_id, hunk_index=i, old_start=h.old_start, old_count=len(old),
                         new_start=h.new_start, new_count=len(new), anchors=anchors, **details))
    return rows


GUIDANCE = {
    "base_only": "Inspect the base issue and verify the head independently.",
    "head_only": "Inspect the head issue before relying on the change.",
    "both": "Inspect issues on both revisions separately.",
    "undetermined": "Check both sources with the project parser and inspect unsupported syntax.",
    "patch_only": "Obtain both complete revisions before attributing a cause.",
    "unsupported": "Review the file type or metadata outside the scanner.",
}


def describe(row):
    def where(side):
        status = row.get(side, {})
        if "state" not in status:
            return ""
        position = f" L{status['line']}" if status.get("line") else ""
        if "opening_line" in status:
            position += f" (opens L{status['opening_line']})"
        label = status['state'].replace("_", " ")
        return f" {side.capitalize()} {label}{position}."

    def anchor(a):
        position = "".join(f" {side} L{a[key]}" for side, key in (("old", "old_line"), ("new", "new_line"))
                           if a[key])
        return f"#{a['observation']}{position}"

    refs = ", ".join(anchor(a) for a in row["anchors"])
    span = f"-{row['old_start']},{row['old_count']} +{row['new_start']},{row['new_count']}"
    return (f"- [ ] File {row['file_index']}, hunk {row['hunk_index']} (`{span}`), observation {refs}."
            f"{where('base')}{where('head')} {GUIDANCE[row['direction']]}")
