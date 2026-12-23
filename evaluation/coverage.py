"""Measure parser coverage on public file patches. No semantic labels are inferred."""
import argparse
import hashlib
import json
from pathlib import Path

from biostat_audit import audit
from biostat_audit.patch import HEADER
from .evaluate import HERE, extract, read


def expand(body, source):
    """Keep the exact +/- lines and insert unchanged context from the pinned after-image."""
    lines = source.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    cursor = before = 0
    result = []
    for line in body.split("\n"):
        header = HEADER.fullmatch(line)
        if header:
            a, _, b, n = header.groups()
            start = int(b) - (0 if n == "0" else 1)
            if not cursor <= start <= len(lines):
                raise ValueError("Inconsistent range")
            result.extend(" " + s for s in lines[cursor:start])
            before += start - cursor
            cursor = start
            if before != int(a) - (0 if header.group(2) == "0" else 1):
                raise ValueError("Inconsistent prior range")
        elif line.startswith((" ", "+", "-")):
            if not line.startswith("-"):
                if cursor >= len(lines) or line[1:] != lines[cursor]:
                    raise ValueError("After-image differs from patch")
                cursor += 1
            if not line.startswith("+"):
                before += 1
            result.append(line)
        elif line != "\\ No newline at end of file":
            raise ValueError("Invalid patch body")
    result.extend(" " + s for s in lines[cursor:])
    before += len(lines) - cursor
    return "\n".join([f"@@ -1,{before} +1,{len(lines)} @@", *result])


def inspect(raw, strict=False):
    report = audit(raw, strict_context=strict)
    return dict(sha256=hashlib.sha256(raw).hexdigest(), hunks=report["hunks"],
                recovery=report["boundary_recovery"],
                decisions=[{k: o[k] for k in ("rule", "status", "old_line", "new_line")}
                           for o in report["observations"]],
                parsed_hunks=report["parsed_hunks"], status=report["status"],
                needs_context=report["needs_context"],
                context_rules=[o["rule"] for o in report["observations"] if o["status"] == "needs_context"],
                signals=[o["rule"] for o in report["observations"] if o["status"] == "review"])


def coverage(cache, strict=False):
    for c in read(HERE / "public.json"):
        data = read(cache / (c["sha"] + ".json"))
        extract(c, data)
        body = next(f["patch"] for f in data["files"] if f["filename"] == c["file"]).rstrip("\n")
        header = "--- a/" + c["file"] + "\n+++ b/" + c["file"] + "\n"
        original = inspect((header + body + "\n").encode(), strict)
        source = (cache / (c["sha"] + ".source")).read_bytes()
        full = expand(body, source.decode("utf-8").replace("\r\n", "\n"))
        yield dict(id=c["id"], source_sha256=hashlib.sha256(source).hexdigest(), original=original,
                   expanded=inspect((header + full + "\n").encode(), strict))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--check", action="store_true", help="Compare digests and results with the saved run")
    parser.add_argument("--strict-context", action="store_true", help="Show direct parsing without recovery")
    args = parser.parse_args()
    if args.check and args.strict_context:
        parser.error("The saved comparison uses the default parser")
    rows = list(coverage(args.cache, args.strict_context))
    if args.check:
        if rows != read(HERE / "file-coverage.json"):
            raise SystemExit("Coverage inputs or results differ from the saved run")
        for mode in ("original", "expanded"):
            reports = [row[mode] for row in rows]
            full = sum(r["parsed_hunks"] == r["hunks"] > 0 for r in reports)
            parsed = sum(r["parsed_hunks"] for r in reports)
            total = sum(r["hunks"] for r in reports)
            context = sum(r["needs_context"] for r in reports)
            recovered = sum(len(r["recovery"]) for r in reports)
            print(f"{mode}  {full}/{len(rows)} complete files, {parsed}/{total} hunks, "
                  f"{recovered} recovered, {context} files requesting context")
    else:
        print(json.dumps(rows, indent=2))
