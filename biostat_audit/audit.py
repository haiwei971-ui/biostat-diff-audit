"""Compare observations on both sides of each text hunk."""
import hashlib
import json
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from itertools import groupby

from . import (fragments, patch, presets, python_rules, r_context, r_cuts, r_diagnostics, r_guards,
               r_linked, r_local, r_options, r_peers, r_rules, r_structural, r_windows)
from .model import QUESTIONS, path_value, protected
from .waivers import apply_suppression, identity

RECOVERY = "paired-14"
RULESET = "experimental-4"
RULES = tuple(k for k in QUESTIONS if k.startswith("BSA-"))
CONTEXT = "needs_context"
REVIEW = "review"
# Dataset/binary-data extensions stay per-file: a changed dataset is a
# BSA-09-relevant event, never aggregated away with documentation files.
DATASET_EXTENSIONS = frozenset({
    "sas7bdat", "xpt", "csv", "tsv", "parquet", "rds", "rdata", "sav",
    "dta", "feather", "arrow", "sas", "xlsx", "xls",
})


def compare(rule, old, new, roots):
    """Return a state and a data-minimized explanation. None means no change of interest."""
    a = old.value if old else None
    b = new.value
    if b is None:
        return CONTEXT, "Unresolved argument, condition or receiver"
    if old and a == b:
        return None
    if rule in ("BSA-17", "BSA-18", "BSA-19"):
        if old is None or a is None:
            return CONTEXT, "Missing comparable survival expression"
        return REVIEW, {
            "BSA-17": "Survival time, interval, origin or censoring type changed",
            "BSA-18": "Event expression or censoring derivation changed",
            "BSA-19": "Survival model response or formula terms changed",
        }[rule]
    if rule in ("BSA-07", "BSA-08"):
        if old is None:
            return None
        if a is None:
            return CONTEXT, "Prior random source unresolved"
        fields = []
        if a[0] != b[0]:
            fields.append("generator configuration changed")
        if a[1] != b[1] and a[1] != "unseeded":
            fields.append("fixed seed removed" if b[1] == "unseeded" else "fixed seed changed")
        return (REVIEW, ", ".join(fields).capitalize()) if fields else None
    if rule == "BSA-15":
        if b == "inactive":
            return None
        if old and a is None:
            return CONTEXT, "Previous fill policy unresolved"
        return REVIEW, "Analysis column fill introduced or changed"
    if rule in ("BSA-11", "BSA-12", "BSA-13", "BSA-14", "BSA-16"):
        if old is None or a is None:
            return CONTEXT, "No comparable baseline for this expression"
        if rule == "BSA-13":
            changes = []
            if a[0] != b[0]:
                changes.append("keys")
            if a[1] != b[1]:
                changes.append("join type")
            if a[2] & ~b[2]:
                changes.append("uniqueness check relaxed")
            return (REVIEW, "Merge changed " + ", ".join(changes)) if changes else None
        return REVIEW, {
            "BSA-11": "Selection predicate changed",
            "BSA-12": "Denominator count definition changed",
            "BSA-14": "Time window predicate changed",
            "BSA-16": "Multiple comparison adjustment method changed",
        }[rule]
    if rule in ("BSA-01", "BSA-02"):
        if rule == "BSA-01" and old and a is None:
            return REVIEW, "Previously conditional skip is now unconditional"
        if old and a is None:
            return CONTEXT, "Prior skip condition unknown"
        return REVIEW, "Test skip introduced" if rule == "BSA-01" else "Environment skip introduced or changed"
    if rule in ("BSA-03", "BSA-04"):
        if old is None or a is None:
            return CONTEXT, "Missing comparable assertion or prior tolerance"
        pairs = [("tolerance", a, b)] if rule == "BSA-03" else list(zip(("rtol", "atol"), a, b))
        changes = [(k, x, y) for k, x, y in pairs if x != y]
        if any("default" in (x, y) for k, x, y in changes):
            if all(y == "default" and x != "default" for k, x, y in changes):
                return REVIEW, "Explicit tolerance removed. Confirm the effective default"
            return CONTEXT, "Effective default tolerance requires version context"
        if any(y > x for k, x, y in changes):
            if any(y < x for k, x, y in changes):
                return CONTEXT, "Absolute and relative limits move in opposite directions"
            return REVIEW, ", ".join(f"{k} {x} -> {y}" for k, x, y in changes)
    elif rule == "BSA-05" and b:
        if old and a is None:
            return CONTEXT, "Prior missing-value handling unknown"
        return REVIEW, "Missing values excluded by summary or row filter"
    elif rule == "BSA-06" and b != "inactive":
        if old is None or a == "inactive":
            return REVIEW, "Row exclusion introduced"
        if a is None or a[0] != b[0]:
            return CONTEXT, "Compare missing-row criteria"
        if a[1] == "*" or (b[1] != "*" and b[1] < a[1]):
            if b[0] == "all":
                return REVIEW, "Fewer columns required to be missing"
            return None
        if b[1] == "*" or a[1] < b[1]:
            if b[0] == "any":
                return REVIEW, "More columns can trigger exclusion"
            return None
        return CONTEXT, "Different subsets require comparison"
    elif rule == "BSA-09":
        if old is None or a is None:
            return CONTEXT, "Input baseline unavailable"
        if isinstance(a, tuple) or isinstance(b, tuple):
            return REVIEW, "Dataset reader or literal input reference changed"
        if protected(a, roots) or protected(b, roots):
            return REVIEW, "Protected input reference changed"
    elif rule == "BSA-10" and protected(b, roots):
        return REVIEW, "Write targets a configured read-only root"
    return None


def match(before, after, hunk):
    """Cancel unchanged calls first. Refuse to guess among repeated candidates."""
    def grouped(items):
        index = defaultdict(list)
        for item in items:
            # A filter can acquire its first time boundary in this patch.
            group = "predicate" if item.rule in ("BSA-11", "BSA-14") else item.rule
            index[(group, item.key)].append(item)
        return index

    def touches(item, lines):
        i = bisect_left(lines, item.start)
        return i < len(lines) and lines[i] <= item.end

    removed, added = sorted(hunk.removed), sorted(hunk.added)
    # Unresolved calls cannot be matched by value. A complete untouched
    # span can still be paired by its ordinal among unchanged diff lines.
    # The rule, receiver/scope, start and end must identify a unique call
    # on both sides. Keep competing edited sites in the normal matcher.
    def anchors(items, first, edits):
        found = defaultdict(list)
        for item in items:
            if item.literal_source and item.call_line and item.call_line == item.end:
                # Require the same surviving reader, pipe and literal source
                # tokens. Moving the reader or changing an argument is not layout.
                idx = bisect_left(edits, item.call_line)
                if idx == len(edits) or edits[idx] != item.call_line:
                    ordinal = item.call_line - first - idx
                    found[item.rule, item.key, ordinal, item.literal_source].append(id(item))
            # An unchanged opening line anchors a multiline default
            # assertion even when a separate edit renamed its test.
            # This never supplies a missing or explicit tolerance.
            if item.rule == "BSA-03" and item.value == "default" and item.start < item.end:
                idx = bisect_left(edits, item.start)
                if idx == len(edits) or edits[idx] != item.start:
                    ordinal = item.start - first - idx
                    found[item.rule, "default-opening", ordinal, item.end-item.start].append(id(item))
            join = item.rule == "BSA-13" and item.start == item.end
            local = (getattr(hunk, "language", None) == "r" and
                     item.rule in ("BSA-01", "BSA-10", "BSA-11", "BSA-14"))
            if ((join or local) and (item.value is None or item.rule == "BSA-01")
                    and not touches(item, edits)):
                ordinal = item.start - first - bisect_left(edits, item.start)
                found[item.rule, item.key, ordinal, item.end-item.start].append(id(item))
        return {key: ids[0] for key, ids in found.items() if len(ids) == 1}

    a = anchors(before, hunk.old_start, removed)
    b = anchors(after, hunk.new_start, added)
    shared = a.keys() & b.keys()
    # Deleting the enclosing if can make an untouched skip unconditional.
    # Match its actual position before cancelling any surviving duplicate.
    index = {id(f): f for f in (*before, *after)}
    for k in a:
        if k in shared and k[0] == "BSA-01":
            prior, current = index[a[k]], index[b[k]]
            if prior.value is None and current.value == "always":
                yield prior, current, False
    kept = {a[k] for k in shared} | {b[k] for k in shared}
    # Diff alignment can keep a skip on a context line while moving the
    # surrounding test boundaries. Require both suites in both revisions.
    def scoped(sites):
        positions = defaultdict(list)
        for (rule, key, ordinal, span), ident in sites.items():
            if rule == "BSA-01" and len(key[0]) == 1 and ident not in kept:
                positions[ordinal, span].append(index[ident])
        return {k: v[0] for k, v in positions.items() if len(v) == 1}

    left_sites, right_sites = scoped(a), scoped(b)
    moves = left_sites.keys() & right_sites.keys()
    if moves:
        try:
            titles = [Counter(r_rules.test_titles(body)) for body in (hunk.old, hunk.new)]
        except SyntaxError:
            titles = []
        already = {f.key for f in before if f.rule == "BSA-01" and f.value == "always"}
        for location in sorted(moves):
            old, new = left_sites[location], right_sites[location]
            if (titles and old.key != new.key and new.key not in already and new.value == "always"
                    and all(c[f.key[0][0]] == 1 for c in titles for f in (old, new))):
                kept.update((id(old), id(new)))
                yield None, new, False
    left = grouped(f for f in before if id(f) not in kept)
    right = grouped(f for f in after if id(f) not in kept)
    def edit_block(item, first, edits):
        pos = bisect_left(edits, item.start)
        return edits[pos] - first - pos

    # Competing replacement sites are local to a contiguous edit. A call
    # already paired by value/operands cannot also account for a deletion.
    def suites(facts):
        # A renamed test may move across several edit blocks. Only
        # recognize a unique, identical sequence of default assertions.
        groups = defaultdict(list)
        for f in facts:
            if f.rule == "BSA-03" and len(f.key) == 3 and f.key[0]:
                groups[f.key[0]].append(f)
        signatures = defaultdict(list)
        for scope, calls in groups.items():
            if all(f.value == "default" for f in calls):
                signatures[tuple(f.key[1:] for f in calls)].append(scope)
        return groups, signatures

    old_groups, prev_suites = suites(before)
    new_groups, next_suites = suites(after)
    def title_edits(body, first, edits):
        out = defaultdict(list)
        try:
            for title, offset in r_rules.test_titles(body, positions=True):
                i = bisect_left(edits, first + offset)
                block = offset - i if i < len(edits) and edits[i] == first + offset else None
                out[(title,)].append(block)
        except SyntaxError:
            # Git -W can start at the closing brace of a previous test.
            # Reuse the checked transition grammar for visible headers.
            try:
                side = r_structural.side(body, first, edits)
                out.clear()
                for k in r_structural.test_headers(side):
                    offset = body.count("\n", 0, side.tokens[k+2].start)
                    i = bisect_left(edits, first + offset)
                    block = offset - i if i < len(edits) and edits[i] == first + offset else None
                    out[((side.words[k+2],),)].append(block)
            except (SyntaxError, ValueError, KeyError, IndexError):
                return {}
        return out

    renamed = set()
    moved_to = set()
    titles = None
    for signature, sources in prev_suites.items():
        targets = next_suites.get(signature, [])
        if (len(sources) == len(targets) == 1 and sources[0] not in new_groups
                and targets[0] not in old_groups):
            if titles is None:
                titles = (title_edits(hunk.old, hunk.old_start, removed),
                          title_edits(hunk.new, hunk.new_start, added))
            blocks = titles[0].get(sources[0], [])
            if len(blocks) == 1 and blocks[0] is not None and blocks == titles[1].get(targets[0]):
                renamed.add(sources[0])
                moved_to.add(targets[0])

    replacements = defaultdict(deque)
    operands = defaultdict(deque)
    used = set()
    removals = []
    for key in dict.fromkeys([*right, *left]):
        candidates = right[key]
        pool = left[key]
        # Reserve identical calls on untouched lines first. Otherwise an
        # inserted duplicate can consume a surviving call (or vice versa).
        unchanged = defaultdict(deque)
        for item in pool:
            if item.value is not None:
                bucket = unchanged[item.value]
                if touches(item, removed):
                    bucket.append(item)
                else:
                    bucket.appendleft(item)
        consumed = set()
        pending = []
        for item in candidates:
            if touches(item, added):
                pending.append(item)
            elif unchanged[item.value]:
                consumed.add(id(unchanged[item.value].popleft()))
            elif len(pool) == len(candidates) == 1 and touches(pool[0], removed):
                # Removing a whole argument line need not add any lines.
                pending.append(item)
        unmatched = []
        for item in pending:
            if unchanged[item.value]:
                consumed.add(id(unchanged[item.value].popleft()))
            else:
                unmatched.append(item)
        remainder = [v for v in pool if id(v) not in consumed]
        # With a surviving duplicate, a different edit elsewhere cannot
        # be assigned the deleted site's tolerance merely by operand key.
        if (key[0] == "BSA-03" and consumed and len(remainder) == len(unmatched) == 1
                and touches(remainder[0], removed) and touches(unmatched[0], added)
                and edit_block(remainder[0], hunk.old_start, removed)
                != edit_block(unmatched[0], hunk.new_start, added)):
            removals.append(remainder[0])
            remainder = []
        if key[0] == "BSA-03" and not remainder:
            for item in unmatched:
                if touches(item, added):
                    block = edit_block(item, hunk.new_start, added)
                    if len(item.key) == 3 and item.key[0] not in moved_to:
                        replacements[block, item.key[0]].append(id(item))
                        operands[block, item.key[1:]].append(id(item))
        if not unmatched and key[0] in ("BSA-03", "BSA-13", "predicate"):
            removals.extend(item for item in remainder if touches(item, removed))
        elif not unmatched and key[0] in ("BSA-07", "BSA-17", "BSA-18", "BSA-19"):
            for item in remainder:
                if touches(item, removed):
                    yield item, None, False
        for item in unmatched:
            ambiguous = len(remainder) > 1 or (bool(remainder) and len(unmatched) > 1)
            prior = remainder[0] if len(remainder) == 1 and not ambiguous else None
            yield prior, item, ambiguous

    for item in removals:
        if item.rule == "BSA-03" and len(item.key) == 3:
            if item.key[0] in renamed:
                continue
            block = edit_block(item, hunk.old_start, removed)
            # A change of operands is local to this test. Across test
            # titles, only the same operands can be a replacement.
            for queue in (operands[block, item.key[1:]], replacements[block, item.key[0]]):
                while queue and queue[0] in used:
                    queue.popleft()
                if queue:
                    used.add(queue.popleft())
                    break
            else:
                yield item, None, False
            continue
        yield item, None, False


def audit(raw, *, roots=None, frames=None, denominators=None, columns=None, filters=None, windows=None,
          strict_context=False, preset=None, after_image=None, after_sha256=None,
          waivers=(), baseline=(), coverage_detail=False, _today=None, _unparsed=None,
          _observation_hunks=None, _source_label=None):
    assisted = after_image is not None or after_sha256 is not None
    if assisted and strict_context:
        raise ValueError("Lookbehind requires default patch mode")
    roots, frames, denominators, columns, filters, windows = presets.scope(
        preset, roots=roots, frames=frames, denominators=denominators, columns=columns,
        filters=filters, windows=windows)
    roots = tuple(sorted(set(roots)))
    frames = tuple(sorted(set(frames)))
    if not roots or any(path_value(r) != r or r == "." for r in roots):
        raise ValueError("Invalid protected root")
    if not frames or any(not s.isidentifier() for s in frames):
        raise ValueError("Invalid frame name")
    denominators, columns, filters, windows = (tuple(sorted(set(group))) for group in
                                               (denominators, columns, filters, windows))
    if not all((denominators, columns, filters, windows)) or set(filters) & set(windows):
        raise ValueError("Invalid analysis policy")
    if any(not s.isidentifier() for s in denominators) or any(
            not s.replace(".", "_").isidentifier() for s in (*filters, *windows)):
        raise ValueError("Invalid policy name")
    if any(not s or not s.isprintable() for s in columns):
        raise ValueError("Invalid analysis column")
    policy = dict(ruleset=RULESET, protected_roots=roots, dataframes=frames,
                  denominators=denominators, columns=columns, filters=filters, windows=windows)
    policy["analysis_revision"] = "r-test-scopes-2"
    policy["diagnostics"] = "r-delimiter-3"
    policy["matching"] = "unchanged-first-5"
    if preset:
        policy["preset"] = preset
    if waivers:
        policy["waivers"] = [dict(rule=w["rule"], path=w["path"], fingerprint=w["fingerprint"],
                                  expires=w["expires"], reason_sha256=hashlib.sha256(
                                      w["reason"].encode()).hexdigest()) for w in waivers]
    if baseline:
        policy["baseline_fingerprints"] = sorted(baseline)
    if not strict_context:
        policy["fragment_recovery"] = RECOVERY
        policy["file_evidence"] = "r-context-10"
    if assisted:
        policy["r_lookbehind"] = r_windows.WINDOW
    record = {
        "schema": "biostat-review/1", "ruleset": RULESET, "mode": "advisory",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "patch_sha256": hashlib.sha256(raw).hexdigest(),
        "policy_sha256": hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest(),
        "rules": list(RULES), "files": 0, "hunks": 0, "parsed_hunks": 0,
        "preset": preset, "context_mode": "strict" if strict_context else RECOVERY,
        "recovered_hunks": 0, "boundary_recovery": [], "file_digests": [],
        "observations": [], "reviewer_decision": None,
    }

    def extract_r(source, start):
        return r_rules.extract(source, start, filters, windows, preset, denominators)

    def analyze(hunk):
        def extract(source, start):
            if hunk.language == "py":
                return python_rules.extract(source, start, frames, denominators, columns, preset)
            return extract_r(source, start)

        if hunk.language not in ("r", "py"):
            return None
        method = scope = None
        try:
            try:
                old = extract(hunk.old, hunk.old_start)
                new = extract(hunk.new, hunk.new_start)
            except SyntaxError:
                if strict_context:
                    raise
                try:
                    old, new, method, scope = fragments.recover(hunk, extract)
                except SyntaxError:
                    if hunk.language != "r":
                        raise
                    try:
                        old, new, method, scope = r_structural.recover(hunk, extract)
                    except (IndexError, KeyError) as exc:
                        raise SyntaxError("Incomplete R frame") from exc
        except (SyntaxError, RecursionError, ValueError, OverflowError):
            return None
        part = r_context.Analysis(hunk, old, new, list(match(old, new, hunk)), method, scope)
        if method in r_cuts.TASKS or method in r_structural.CHECKS:
            part.evidence = method
        return part

    grouped_sources = False

    def files():
        nonlocal grouped_sources
        hunks = patch.parse(raw)
        if assisted:
            hunks = list(hunks)
            lines = r_windows.verify(hunks, after_image, after_sha256)
            record["after_sha256"] = after_sha256
        for _, group in groupby(hunks, key=lambda h: h.file_id):
            rows = [(h, analyze(h)) for h in group]
            if not strict_context and rows[0][0].language == "r":
                for j, kind, peers in r_linked.linked(rows, extract_r):
                    h = rows[j][0]
                    rows[j] = h, r_context.Analysis(h, [], [], [], kind, evidence=kind, peer_hunks=peers)
                for i in range(1, len(rows)):
                    first, last = rows[i-1][0], rows[i][0]
                    if rows[i-1][1] or rows[i][1] or "expect_identical" not in first.old:
                        continue
                    try:
                        recovered = r_cuts.vector_pair(first, last, extract_r)
                    except (SyntaxError, ValueError, KeyError, IndexError, OverflowError, RecursionError):
                        continue
                    for j, peer, (old, new) in ((i-1, i, recovered[0]), (i, i-1, recovered[1])):
                        h = rows[j][0]
                        part = r_context.Analysis(h, old, new, list(match(old, new, h)), "r-test-vector",
                                                  evidence="r-test-vector", peer_hunks=(peer,))
                        rows[j] = h, part
            if not strict_context and rows[0][0].language == "r" and all(part for _, part in rows):
                parts = [part for _, part in rows]
                if len(parts) > 1:
                    r_context.resolve(parts)
                    if not assisted:
                        r_peers.corroborate(parts)
                if assisted:
                    r_windows.complete(parts, lines, extract_r, match)
                    grouped_sources = r_windows.group_sources(parts, match)
                r_local.resolve(parts)
                r_options.resolve(parts, r_local.fields)
                r_guards.relocation(parts)
                r_structural.resolve(parts, match)
            yield from rows

    seen_files = set()
    labels = {}
    owners = {}
    aggregated = {}  # summary -> dict(entries=[...], position=int)
    file_offset = 0
    for hunk, part in files():
        record["files"] = hunk.file_id
        if hunk.file_id not in seen_files:
            file_offset = record["hunks"]
            seen_files.add(hunk.file_id)
            labels[hunk.file_id] = _source_label or hunk.label
            record["file_digests"].append(dict(
                file_index=hunk.file_id,
                path_sha256=hashlib.sha256(hunk.label.encode("utf-8")).hexdigest(),
            ))
        record["hunks"] += 1

        source_lines = None
        prior = current = None

        def emit(rule, state, reason, line, old_line=None):
            nonlocal source_lines
            priority = "medium" if rule in ("BSA-02", "BSA-07", "BSA-08") else "high"
            row = dict(priority=priority if state == REVIEW else "unassessed",
                       rule=rule, status=state, file_index=hunk.file_id, old_line=old_line, new_line=line,
                       summary=reason, question=QUESTIONS[rule])
            if state == REVIEW:
                if source_lines is None:
                    source_lines = ((hunk.old_start, hunk.old.split("\n")), (hunk.new_start, hunk.new.split("\n")))
                row["fingerprint"] = identity(labels[hunk.file_id], row, prior, current, source_lines)
            record["observations"].append(row)
            if _observation_hunks is not None or _unparsed is not None:
                owners[id(row)] = [(record["hunks"], part is None)]

        def coverage_emit(summary, line):
            label = labels[hunk.file_id]
            ext = label.rpartition(".")[2].lower() if "." in label.rpartition("/")[2] else ""
            sensitive = (coverage_detail or hunk.language == "cross-language"
                         or ext in DATASET_EXTENSIONS or protected(label, roots))
            if sensitive:
                emit("coverage", CONTEXT, summary, line)
                return
            bucket = aggregated.setdefault(summary, dict(entries=[], position=len(record["observations"])))
            bucket["entries"].append(dict(file_index=hunk.file_id, extension=ext or "(none)",
                                          hunk_index=record["hunks"]))

        if hunk.language == "non-text":
            coverage_emit("Binary or metadata-only file change skipped", None)
            continue
        if hunk.language not in ("r", "py"):
            coverage_emit("Unsupported file type or language transition", hunk.new_start or None)
            continue
        if part is None:
            issues = r_diagnostics.repeated_edits(hunk)
            if issues:
                for diagnostic in issues:
                    emit("coverage", CONTEXT, *diagnostic)
                continue
            issue = r_diagnostics.locate(hunk)
            if issue:
                emit("coverage", CONTEXT, *issue)
            else:
                emit("coverage", CONTEXT, "Incomplete or unsupported source fragment", hunk.new_start or None)
            continue
        old = part.before
        if part.method:
            if part.scope:
                emit("scope", CONTEXT, *part.scope)
            if part.method != "r-heading-check":
                record["recovered_hunks"] += 1
            recovery = dict(file_index=hunk.file_id, hunk_index=record["hunks"], method=part.method,
                            old_start=hunk.old_start, new_start=hunk.new_start)
            if part.guard_candidates:
                recovery.update(evidence="repeated-test-guard", candidate_old_lines=list(part.guard_candidates),
                                new_line=part.guard_line)
            if part.prefix_lines:
                recovery["verified_prefix_lines"] = part.prefix_lines
            if part.evidence:
                recovery["evidence"] = part.evidence
                if part.evidence in r_options.CHECKS:
                    recovery["unverified_scope"] = True
                if part.evidence in r_local.CHECKS:
                    recovery.update(caller_verified=False, qc_check=r_local.CHECKS[part.evidence])
                if part.peer_hunks:
                    recovery.update(supporting_hunks=[file_offset+1+i for i in part.peer_hunks],
                                    caller_verified=False)
                if part.handler_lines:
                    recovery.update(old_line=part.handler_lines[0], new_line=part.handler_lines[1])
                elif part.candidates:
                    recovery["ambiguous_model"] = part.candidates
                elif part.evidence_lines:
                    recovery.update(unchanged_old_line=part.evidence_lines[0], new_line=part.evidence_lines[1])
                elif not part.scope:
                    recovery.update(old_line=min(hunk.removed, default=None), new_line=min(hunk.added, default=None))
            record["boundary_recovery"].append(recovery)
        if part.moves:
            record.setdefault("moved_tests", []).extend(
                dict(file_index=hunk.file_id, **move) for move in part.moves)
        record["parsed_hunks"] += 1
        if not hunk.new.strip() and hunk.removed:
            emit("coverage", CONTEXT, "Deleted fragment needs review", None, hunk.old_start)
        had_explicit_tol = any(
            f.rule == "BSA-03" and f.value != "default"
            and any(n in hunk.removed for n in range(f.start, f.end + 1))
            for f in old
        )
        had_explicit_allclose = any(
            f.rule == "BSA-04" and f.value != ("default", "default")
            and any(n in hunk.removed for n in range(f.start, f.end + 1))
            for f in old
        )
        had_explicit_tte_censor = any(
            f.rule == "BSA-18" and not f.implicit and f.key[:1] == ("tte_censor",)
            and any(n in hunk.removed for n in range(f.start, f.end + 1))
            for f in old
        )
        for prior, current, ambiguous in part.matches:
            if current is None:
                if prior.implicit:
                    continue
                if prior.rule in ("BSA-03", "BSA-11", "BSA-13", "BSA-14"):
                    emit(prior.rule, REVIEW, {
                        "BSA-03": "Equality assertion removed or replaced. Confirm equivalent coverage",
                        "BSA-11": "Selection predicate deleted; confirm the analysis set",
                        "BSA-13": "Join deleted; confirm row counts and keys downstream",
                        "BSA-14": "Time-window predicate deleted; confirm the window",
                    }[prior.rule], None, prior.start)
                elif prior.rule != "BSA-07":
                    emit(prior.rule, CONTEXT, "Previous survival expression no longer paired", None, prior.start)
                elif prior.value is None:
                    emit(prior.rule, CONTEXT, "Unresolved seed call removed", None, prior.start)
                elif prior.value[1] != "unseeded":
                    emit(prior.rule, REVIEW, "Fixed R seed removed", None, prior.start)
                continue
            rule = "BSA-14" if prior and prior.rule == "BSA-14" else current.rule
            if prior is None and not ambiguous:
                if current.implicit and not had_explicit_tte_censor:
                    continue
                if rule == "BSA-03" and current.value == "default" and not had_explicit_tol:
                    continue
                if rule == "BSA-04" and current.value == ("default", "default") and not had_explicit_allclose:
                    continue
            result = (CONTEXT, "Several possible call matches") if ambiguous else compare(
                rule, prior, current, roots)
            if result and current.key == ("cropped-tolerance",) and result[0] == REVIEW:
                result = REVIEW, "Visible tolerance increased in a cropped test. Confirm the assertion"
            if result:
                emit(rule, *result, current.call_line or current.start,
                     (prior.call_line or prior.start) if prior else None)
    # Materialize aggregated coverage rows at their first-occurrence position.
    for summary, bucket in sorted(aggregated.items(), key=lambda kv: kv[1]["position"], reverse=True):
        entries = bucket["entries"]
        extensions = dict(sorted(Counter(e["extension"] for e in entries).items()))
        dist = ", ".join(f".{ext}×{n}" if ext != "(none)" else f"(no extension)×{n}"
                         for ext, n in sorted(extensions.items(), key=lambda kv: -kv[1])[:8])
        row = dict(priority="unassessed", rule="coverage", status=CONTEXT,
                   file_index=entries[0]["file_index"], old_line=None, new_line=None,
                   summary=f"{summary} (aggregated: {len(entries)} files; {dist})",
                   question=QUESTIONS["coverage"],
                   aggregated_count=len(entries), extensions=extensions,
                   file_indices=sorted({e["file_index"] for e in entries}))
        record["observations"].insert(bucket["position"], row)
        if _observation_hunks is not None or _unparsed is not None:
            owners[id(row)] = [(e["hunk_index"], True) for e in entries]
    # An unpaired join deletion may precede a new join elsewhere in
    # the file. Present these in source order regardless of hunk splits.
    joins = defaultdict(list)
    rows = record["observations"]
    for slot, row in enumerate(rows):
        if row["rule"] == "BSA-13":
            joins[row["file_index"]].append(slot)
    for slots in joins.values():
        if any(rows[i]["new_line"] is None for i in slots):
            ordered = sorted((rows[i] for i in slots), key=lambda r: r["new_line"] or r["old_line"])
            for i, row in zip(slots, ordered):
                rows[i] = row
    if grouped_sources:
        record["observations"].sort(key=lambda o: o["rule"] not in r_context.SURVIVAL)
    # Consumers can see an outstanding check even when the rule list is empty.
    record["unverified_callers"] = sum(item.get("caller_verified") is False
                                       for item in record["boundary_recovery"])
    if waivers or baseline:
        kept, suppressed, expired = apply_suppression(
            record["observations"], labels, waivers, baseline, today=_today)
        record["observations"] = kept
        record["suppressed"] = suppressed
        record["expired_waivers"] = expired
    # Index only the final ordered queue. Suppression can remove earlier rows.
    if _observation_hunks is not None or _unparsed is not None:
        for index, row in enumerate(record["observations"], 1):
            for owner, missing in owners[id(row)]:
                if _observation_hunks is not None:
                    _observation_hunks.append(owner)
                if _unparsed is not None and missing:
                    _unparsed.setdefault(owner, []).append(index)
    statuses = {o["status"] for o in record["observations"]}
    record["status"] = REVIEW if REVIEW in statuses else CONTEXT if CONTEXT in statuses else "no_signal"
    record["needs_context"] = CONTEXT in statuses
    record["attention_required"] = bool(record["observations"] or record["unverified_callers"]
                                        or record["parsed_hunks"] < record["hunks"])
    return record
