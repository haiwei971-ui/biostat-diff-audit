"""Run a local audit, verify its evidence and hand unresolved work to a human."""
import argparse
import json
from pathlib import Path
import sys

from .inputs import check_patch, read_local
from .patch import LIMIT, OverlappingHunks, parse
from .policy import load_policy
from .repository import committed_blob, diff_commits
from .verification import (VerificationError, digest, discrepancies, encoded, plan,
                           read_receipt, require, save)


MESSAGES = {
    "arguments": "Use a patch or --repo with --base, and exactly one of --out or --check.",
    "repair_options": "Use --repair-to with --check and an independently retained --receipt-sha256.",
    "input": "Provide a regular patch file within the scanner limit or use - for stdin.",
    "patch_digest": "Verify the expected SHA-256 against the original diff bytes.",
    "repository": "Check the trusted local repository and both committed revisions.",
    "whole_file": "The full comparison failed. Check both pinned commits and the whole-file size limit.",
    "different_commits": "The two scans used different commits. Stop and verify the local repository.",
    "caller_source": "Could not confirm caller source against the pinned Git blobs. Check the local revisions.",
    "different_context": "Visible context differs or the full scan has incomplete ranges. Check both revisions.",
    "different_edits": "Changed line coordinates or text differ between scans. Inspect both revisions.",
    "different_files": "File identities changed between passes. Inspect both diffs.",
    "policy": "Check the trusted policy and preset.",
    "analysis": "Check the patch format, coverage limits and policy. No verified result is available.",
    "contract_failed": "Scanner or report consistency checks failed. Preserve the input for investigation.",
    "previous_caller_format": "Use the original trusted revision for this older caller receipt. Keep both runs separate.",
    "previous_schema": "Use the original trusted verifier revision to replay this v1 receipt. Keep the original intact.",
    "receipt_invalid": "Keep the original directory. Recover the original receipt separately or start a new run.",
    "receipt_digest": "The receipt differs from the independent digest. Stop and inspect its provenance.",
    "replay_mismatch": "Check the exact patch, revisions, policy, preset and tool revision. Do not repair.",
    "unsafe_layout": "Use the original directory without links, special files or unexpected entries.",
    "damaged": "Preserve this run. With an independent receipt digest use --repair-to for a new copy.",
    "readback_failed": "The new files failed readback. Retain the incomplete directory for inspection.",
    "output": "Use a new directory under a writable private parent, outside the original run.",
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise VerificationError("arguments")


def options(argv):
    parser = Parser(prog="biostat-verify", description=__doc__, allow_abbrev=False,
                    epilog="Exit 0 for verified evidence with no pending flags, 1 for human review, 2 on error.")
    parser.add_argument("patch", type=Path, nargs="?", help="UTF-8 unified diff or - for stdin")
    parser.add_argument("--repo", type=Path, help="Trusted local Git root for two passes")
    parser.add_argument("--base", help="Base revision for --repo")
    parser.add_argument("--head", help="Target revision for --repo (default HEAD)")
    parser.add_argument("--preset", choices=("cdisc",))
    parser.add_argument("--policy", type=Path, help="Trusted local policy JSON")
    parser.add_argument("--patch-sha256", help="Expected digest of the primary diff bytes")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="Create a new private evidence directory")
    mode.add_argument("--check", type=Path, help="Recompute and verify an existing evidence directory")
    parser.add_argument("--receipt-sha256", help="Independent digest of receipt.json for --check")
    parser.add_argument("--repair-to", type=Path, help="On derivative damage only, rebuild once in a NEW directory")
    args = parser.parse_args(argv)
    if args.repo is not None:
        require(args.patch is None and args.base and args.head != "", "arguments")
    else:
        require(args.patch is not None and args.base is None and args.head is None, "arguments")
    if args.repair_to is not None or args.receipt_sha256 is not None:
        require(args.check and args.receipt_sha256, "repair_options")
    return args


def primary_diff(repo, base, head):
    raw, pair = diff_commits(repo, base, head)
    try:
        for _ in parse(raw):
            pass
    except OverlappingHunks:
        replacement, retry = diff_commits(repo, pair["base_commit"], pair["head_commit"], unified_only=True)
        for key in ("base_commit", "head_commit"):
            require(retry[key] == pair[key], "different_commits")
        retry["context_retry"] = dict(reason="overlapping_git_hunks", discarded_sha256=digest(raw),
                                      replacement="unified_3")
        return replacement, retry
    return raw, pair


def execute(argv):
    stage = "arguments"
    try:
        args = options(argv)
        original = created = None
        if args.check:
            original, created = read_receipt(args.check, args.receipt_sha256)
        if args.repo:
            stage = "repository"
            raw, pair = primary_diff(args.repo, args.base, args.head or "HEAD")
        else:
            stage = "input"
            raw = sys.stdin.buffer.read(LIMIT + 1) if str(args.patch) == "-" else read_local(args.patch)
            require(0 < len(raw) <= LIMIT, stage)
            pair = None
        stage = "patch_digest"
        check_patch(raw, args.patch_sha256)
        inputs = {"primary": (raw, pair)}
        if pair:
            stage = "whole_file"
            inputs["whole"] = diff_commits(args.repo, pair["base_commit"], pair["head_commit"], whole_file=True)
        stage = "policy"
        policy = load_policy(args.policy) if args.policy else {}
        stage = "analysis"

        def blobs(label):
            return tuple(committed_blob(args.repo, pair[key], label) for key in ("base_commit", "head_commit"))

        receipt, bundles = plan(inputs, preset=args.preset, policy=policy, created=created,
                                blob_reader=blobs if pair else None)
        expected = encoded(receipt)
        damaged = []
        if args.check:
            if original != expected and "caller_replay" in receipt:
                prior = json.loads(original)
                if prior.get("schema") == receipt["schema"] and "caller_replay" not in prior:
                    raise VerificationError("previous_caller_format")
            require(original == expected, "replay_mismatch")
            stage = "unsafe_layout"
            damaged = discrepancies(args.check, receipt, bundles)
            legacy = damaged == ["REVIEW.html"] and not (args.check / "REVIEW.html").exists()
            if legacy:
                # Pre-0.2.0 bundles predate REVIEW.html. That is a format
                # migration, not damage: verify the rest and say so.
                damaged = []
            if damaged and not args.repair_to:
                return failure("damaged", damaged)
            operation = "verified"
            if damaged:
                stage = "output"
                require(not args.repair_to.resolve().is_relative_to(args.check.resolve()), stage)
                save(args.repair_to, receipt, bundles)
                operation = "rebuilt"
        else:
            stage = "output"
            save(args.out, receipt, bundles)
            operation = "created"
        result = dict(operation=operation, evidence_verified=True,
                      receipt_sha256=digest(expected), **receipt)
        if damaged:
            result["original_differences"] = damaged
        if args.check and legacy:
            result["legacy_bundle"] = ("Bundle predates REVIEW.html (added in 0.2.0). "
                                       "All other files verified. Use --repair-to with the "
                                       "receipt digest to rebuild a current-format copy; "
                                       "keep the original intact.")
        return result, int(receipt["attention_required"])
    except VerificationError as exc:
        return failure(str(exc))
    except (OSError, ValueError, RuntimeError, OverflowError, KeyError, TypeError, IndexError):
        return failure(stage)


def failure(code, damaged=None):
    result = dict(operation="stopped", evidence_verified=False, attention_required=True,
                  reviewer_decision=None, code=code, message=MESSAGES[code])
    if damaged:
        result["original_differences"] = damaged
    return result, 2


def main():
    result, code = execute(sys.argv[1:])
    try:
        print(json.dumps(result, indent=2, allow_nan=False), flush=True)
    except OSError:
        return 2
    return code


if __name__ == "__main__":
    raise SystemExit(main())
