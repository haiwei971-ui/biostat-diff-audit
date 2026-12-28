"""Restore clipped R frames from committed blobs and independently rescan the edits."""
from bisect import bisect_right
from hashlib import sha256

from . import coverage, r_rules as r
from .audit import audit
from .patch import LINE_LIMIT, parse
from .r_edges import require

SUPPORTED = {"r-shared-frame", "r-test-transition", "r-field-frame", "r-literal-frame"}
MAX_TASKS = 32
MAX_PADDING = 512


def sha(data):
    return sha256(data).hexdigest()


def callers(report):
    return [t for t in report["boundary_recovery"] if t.get("caller_verified") is False]


class Source:
    """A line and delimiter index made from one pinned blob, independent of the strict report."""

    def __init__(self, data):
        self.digest = sha(data)
        self.source = data.decode("utf-8").replace("\r\n", "\n").removesuffix("\n")
        self.lines = self.source.split("\n")
        require(len(self.lines) <= LINE_LIMIT)
        breaks = [i for i, c in enumerate(self.source) if c == "\n"]
        require(coverage.r_groups(self.source)["state"] == "balanced")
        tokens, self.pairs = r.tokenize(self.source)
        self.starts = [bisect_right(breaks, t.start)+1 for t in tokens]
        self.ends = [bisect_right(breaks, t.end-1)+1 for t in tokens]
        self.words = [t.text for t in tokens]
        self.opening = {v: k for k, v in self.pairs.items()}

    def frame(self, i, method):
        """Identify the outermost spanning call or function, never a heading hint."""
        words = self.words
        require(i > 0)
        if words[i] == "{":
            require(method == "r-shared-frame" and i-1 in self.opening)
            start = self.opening[i-1]-1
            require(start >= 0 and words[start] == "function")
            # A changed assignment target is a different scope even if the
            # formals are identical. Keep names in memory only.
            if start >= 2 and words[start-1] in ("<-", "="):
                require(r.SIMPLE_NAME.fullmatch(words[start-2]))
                start -= 2
                require(not start or words[start-1] not in ("$", "@", "::", ":::"))
            return start, "function", tuple(words[start:i])
        require(words[i] == "(" and r.SIMPLE_NAME.fullmatch(words[i-1]))
        start = i-1
        if start >= 2 and words[start-1] == "::":
            start -= 2
            require(r.SIMPLE_NAME.fullmatch(words[start]))
        require(not start or words[start-1] not in ("$", "@", "::", ":::"))
        end = self.pairs[i]
        if method in ("r-test-transition", "r-literal-frame"):
            require(words[i-1] in ("test_that", "test_with_dir", "assert") and i+4 < end)
            require(r.text_literal(words[i+1:i+2]) and words[i+2:i+4] == [",", "{"]
                    and self.pairs.get(i+3) == end-1)
            return start, "test", tuple(words[start:i+4])
        require(method == "r-field-frame" and words[i-1] not in r.RESERVED)
        return start, "call", tuple(words[start:i])

    def window(self, first, visible, method):
        last = first + len(visible)-1
        require(first > 0 and visible and self.lines[first-1:last] == visible)
        lo, hi = first, last
        signature, kinds = [], []
        for edge, cut in (("left", first-1), ("right", last)):
            spanning = [i for i, j in self.pairs.items() if self.starts[i] <= cut < self.ends[j]]
            literals = [i for i, (a, b) in enumerate(zip(self.starts, self.ends)) if a <= cut < b]
            if literals:
                require(method == "r-literal-frame" and len(literals) == 1 and spanning)
                token = self.words[literals[0]]
                require(token.startswith(('"', "'")))
                signature.append((edge, "literal", token))
                kinds.append("literal")
            if spanning:
                op = min(spanning)
                start, kind, identity = self.frame(op, method)
                signature.append((edge, kind, identity, tuple(self.words[j] for j in sorted(spanning))))
                kinds.append(kind)
                lo, hi = min(lo, self.starts[start]), max(hi, self.ends[self.pairs[op]])
        if not signature and method == "r-shared-frame":
            # A cropped pipe can end between two complete calls. Only follow
            # explicit pipes into simple, named calls with real closing tokens.
            k = bisect_right(self.ends, last)-1
            require(k > 0 and self.words[k] in r.PIPES and self.words[k-1] == ")")
            while k < len(self.words) and self.words[k] in r.PIPES:
                require(k+2 in self.pairs and self.words[k+2] == "("
                        and r.SIMPLE_NAME.fullmatch(self.words[k+1]) and self.starts[k+1] > self.ends[k])
                signature.append(("pipe", self.words[k], self.words[k+1]))
                k = self.pairs[k+2]+1
            require(k == len(self.words) or self.starts[k] > self.ends[k-1])
            hi = self.ends[k-1]
            kinds.append("pipe")
        require(signature and (method != "r-literal-frame" or "literal" in kinds))
        # Never start after a dangling operator from a previous statement.
        before = bisect_right(self.ends, lo-1)-1
        if before >= 0:
            require(self.words[before] not in r.PIPES | r.CONTINUE | {"::", ":::", "~", "@"})
        require(0 < first-lo + hi-last <= MAX_PADDING)
        prefix, suffix = self.lines[lo-1:first-1], self.lines[last:hi]
        return prefix, suffix, signature, dict(start=lo, end=hi, frames=kinds, blob_sha256=self.digest)


def padded_patch(h, prefix, suffix):
    """Reproduce both visible sides at their original absolute coordinates."""
    old, new = coverage.sides(h)
    extra = len(prefix) + len(suffix)
    header = f"@@ -{h.old_start-len(prefix)},{len(old)+extra} +{h.new_start-len(prefix)},{len(new)+extra} @@"
    lines = ["--- a/window.R", "+++ b/window.R", header, *(" " + line for line in prefix)]
    i = j = 0
    while i < len(old) or j < len(new):
        if h.old_start+i in h.removed:
            lines.append("-" + old[i])
            i += 1
        elif h.new_start+j in h.added:
            lines.append("+" + new[j])
            j += 1
        else:
            require(i < len(old) and j < len(new) and old[i] == new[j])
            lines.append(" " + old[i])
            i, j = i+1, j+1
    lines.extend(" " + line for line in suffix)
    raw = ("\n".join(lines) + "\n").encode()
    expanded, = parse(raw)
    require(expanded.removed == h.removed and expanded.added == h.added)
    require(coverage.sides(expanded) == (prefix+old+suffix, prefix+new+suffix))
    return raw


def restore(task, h, full, sources, expected, preset, policy):
    old, new = coverage.sides(h)
    a, b = sources
    x, y, key, base = a.window(h.old_start, old, task["evidence"])
    u, v, other, head = b.window(h.new_start, new, task["evidence"])
    require(x == u and y == v and key == other)
    for info, edits, local in ((base, full.removed, h.removed), (head, full.added, h.added)):
        require({i for i in edits if info["start"] <= i <= info["end"]} == local)
    raw = padded_patch(h, x, y)
    scan = audit(raw, strict_context=True, preset=preset, _source_label=h.label, **policy)
    require(scan["hunks"] == scan["parsed_hunks"] == 1 and not scan["boundary_recovery"]
            and not scan["unverified_callers"] and scan["reviewer_decision"] is None)
    observations = [dict(o, file_index=h.file_id) for o in scan["observations"]]
    require(observations == expected)
    entire = all(info["start"] == 1 and info["end"] == len(src.lines)
                 for info, src in ((base, a), (head, b)))
    return dict(base=base, head=head, added_before=len(x), added_after=len(y), whole_window=entire,
                window_sha256=sha(raw), policy_sha256=scan["policy_sha256"],
                observations=len(observations), status="restored")


def replay(first, strict, hunks, complete, owners, reader, preset, policy):
    """All unsupported, ambiguous or evidence-changing attempts remain open."""
    rows, pending = [], []
    files = {h.file_id: h for h in complete}
    cache = {}
    eligible = all(report["parsed_hunks"] == report["hunks"] for report in (first, strict))
    if len(owners) != len(first["observations"]):
        raise ValueError("Missing observation index")
    for index, task in enumerate(callers(first)):
        i, f = task["hunk_index"], task["file_index"]
        h, full = hunks[i-1], files[f]
        row = dict(file_index=f, hunk_index=i, method=task["method"], status="open")
        if not eligible:
            row["reason"] = "incomplete_pass_coverage"
        elif index >= MAX_TASKS:
            row["reason"] = "task_limit_exceeded"
        elif h.language != "r" or h.file_id != f:
            row["reason"] = "unsupported_language"
        elif task.get("supporting_hunks"):
            row["reason"] = "supporting_hunks_present"
        elif task.get("evidence") != task["method"] or task["method"] not in SUPPORTED:
            row["reason"] = "unsupported_method"
        elif not (full.old_start and full.new_start):
            row["reason"] = "missing_file_endpoint"
        else:
            if f not in cache:
                data = reader(h.label)
                if tuple(blob.decode("utf-8").replace("\r\n", "\n").removesuffix("\n")
                         for blob in data) != (full.old, full.new):
                    raise ValueError("Source mismatch")
                try:
                    cache[f] = tuple(Source(blob) for blob in data)
                except (SyntaxError, RecursionError, ValueError, OverflowError):
                    cache[f] = None
            if not cache[f]:
                row["reason"] = "source_unparseable"
            else:
                expected = [o for j, o in zip(owners, first["observations"]) if j == i]
                try:
                    proof = restore(task, h, full, cache[f], expected, preset, policy)
                    require(proof["policy_sha256"] == strict["policy_sha256"])
                    row.update(proof)
                except (SyntaxError, RecursionError, ValueError, OverflowError, IndexError, KeyError):
                    row["reason"] = "window_or_replay_rejected"
        rows.append(row)
        if row["status"] == "open":
            pending.append(task)
    return rows, pending
