"""Render advisory findings as SARIF 2.1.0. No source snippets are emitted."""
import hashlib

from . import __version__
from .model import QUESTIONS

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
TOOL_NAME = "Harvey Biostat Diff Audit"
TOOL_VERSION = __version__
TOOL_URI = "https://github.com/haiwei971-ui/biostat-diff-audit"
MEDIUM_RULES = {"BSA-02", "BSA-07", "BSA-08"}


def _rule_level(rule):
    if rule == "coverage" or rule in MEDIUM_RULES:
        return "note"
    return "warning"


def _result_level(obs):
    if obs["status"] != "review":
        return "note"
    return "note" if obs["rule"] in MEDIUM_RULES else "warning"


def _fingerprint(obs):
    raw = f"{obs['rule']}:{obs['file_index']}:{obs['new_line']}:{obs['old_line']}:{obs['summary']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def sarif(report, *, file_uris=None):
    """Convert an audit report dict to SARIF 2.1.0.

    By default artifact URIs are redacted placeholders (`file-<N>`). Pass
    `file_uris={file_index: relative_posix_path}` only when a trusted caller
    explicitly opts in to repository-relative paths for GitHub Code Scanning.
    """
    if report["status"] == "error":
        raise ValueError("Cannot render SARIF from an error report")
    uris = file_uris or {}
    rules = [
        {
            "id": rule_id,
            "shortDescription": {"text": rule_id},
            "help": {"text": question},
            "defaultConfiguration": {"level": _rule_level(rule_id)},
        }
        for rule_id, question in QUESTIONS.items()
    ]
    results = []
    for obs in report["observations"]:
        uri = uris.get(obs["file_index"]) or f"file-{obs['file_index']}"
        physical = {"artifactLocation": {"uri": uri}}
        if obs["new_line"] is not None:
            physical["region"] = {"startLine": max(1, int(obs["new_line"]))}
        elif obs["old_line"] is not None:
            physical["region"] = {"startLine": max(1, int(obs["old_line"]))}
        item = {
            "ruleId": obs["rule"],
            "level": _result_level(obs),
            "message": {"text": f"{obs['summary']} — {obs['question']}"},
            "locations": [{"physicalLocation": physical}],
            "partialFingerprints": {"primaryLocationLineHash": _fingerprint(obs)},
            "properties": {
                "status": obs["status"],
                "priority": obs["priority"],
                "file_index": obs["file_index"],
                "old_line": obs["old_line"],
                "new_line": obs["new_line"],
            },
        }
        results.append(item)
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": TOOL_NAME,
                        "version": TOOL_VERSION,
                        "informationUri": TOOL_URI,
                        "rules": rules,
                    }
                },
                "results": results,
                "properties": {
                    "mode": report["mode"],
                    "status": report["status"],
                    "needs_context": report["needs_context"],
                    "ruleset": report["ruleset"],
                    "preset": report["preset"],
                    "patch_sha256": report["patch_sha256"],
                    "policy_sha256": report["policy_sha256"],
                    "reviewer_decision": report["reviewer_decision"],
                },
            }
        ],
    }
