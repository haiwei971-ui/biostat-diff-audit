"""Check private review returns without opening predictions or printing vote contents."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from biostat_audit.inputs import read_local
from .blind1000 import manifest
from .human1000 import ballot, reconcile, validate_key


# Digests of the original exports. The coordinator archive is checked as opaque bytes.
PACKETS = {
    "Harvey-1000-A.html": "88989c0ed7dfb627a325fe370d2ad618af49213e6e1d2d30af173e3b55aa62a7",
    "Harvey-1000-B.html": "0e3cd89c2bbcc21acab9530e42c4922980b6882c17281d41062af8835c50b6d2",
    "Harvey-1000-Coordinator.zip": "28a3a5b15d3138e4a7bace2f78bd2cf732d2b586e51993615e01173e8ba534fc",
}


def check_packets(folder):
    failed = []
    for name, expected in PACKETS.items():
        try:
            raw = read_local(folder / name, 2_000_000, follow_links=False)
            if hashlib.sha256(raw).hexdigest() == expected:
                continue
        except OSError:
            pass
        failed.append(name)
    if failed:
        return {"state": "invalid_material", "check": failed}
    return {"state": "packets_verified", "coordinator_archive_private": True}


def unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate field")
        result[name] = value
    return result


def invalid_number(_):
    raise ValueError("Invalid number")


# 1,000 decisions with up to 2,000 characters of rationale each, including JSON escapes.
MAX_BYTES = 16 * 1024 * 1024


def load(path):
    raw = read_local(path, MAX_BYTES, follow_links=False)
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversized material")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_number)


def check_names(folder):
    """A second download can silently leave an obsolete final in the expected slot."""
    for entry in folder.iterdir():
        name = entry.name.casefold()
        for role in "ABC":
            stem = f"Harvey-1000-{role}-final"
            if name.startswith(stem.casefold()) and name.endswith(".json") and entry.name != stem + ".json":
                raise ValueError("Ambiguous final filename")


def inspect(folder, key):
    """Only completed returns count. Never modify the ballots, locks or dispute set."""
    check_names(folder)
    ballots = {}
    for role in "ABC":
        file = folder / f"Harvey-1000-{role}-final.json"
        try:
            data = load(file)
        except FileNotFoundError:
            continue
        if set(data) != {"role", "reviewer", "complete", "manifest", "decisions"}:
            raise ValueError("Unexpected return format")
        if not isinstance(data["reviewer"], str) or not data["reviewer"].strip():
            raise ValueError("Missing reviewer")
        if (not isinstance(data["decisions"], list) or len(data["decisions"]) > len(key[role])
                or any(not isinstance(item, dict) or set(item) != {"token", "label", "rule", "reason", "seconds"}
                       for item in data["decisions"])):
            raise ValueError("Invalid ballot")
        if role != "C":
            ballot(data, role, key, set(key[role].values()))
        ballots[role] = data

    missing = [role for role in "AB" if role not in ballots]
    if missing:
        if "C" in ballots:
            raise ValueError("Adjudication without both independent returns")
        return dict(state="awaiting_independent_returns", missing=missing)
    stats, labels, needed = reconcile(key, ballots["A"], ballots["B"], ballots.get("C"))
    if needed:
        return dict(state="awaiting_adjudication", disputed=len(needed))
    return dict(state="ready_to_lock", cases=len(labels), disputed=stats["disputed"],
                external_independence_check_required=True)


def explain(status):
    if status["state"] == "packets_verified":
        return ("三份原件校验通过。A、B 各只收自己对应的 HTML 文件。"
                "协调人单独保管 ZIP。请勿发送整个目录、扫描结果或密钥。")
    if "check" in status:
        return "请暂停发放，核对以下文件的原始名称和内容。" + "、".join(status["check"])
    if status["state"] == "awaiting_independent_returns":
        roles = "、".join(status["missing"])
        return f"等待 {roles} 的独立终稿。只收原始导出的 final.json，草稿不计入。"
    if status["state"] == "awaiting_adjudication":
        return f"有 {status['disputed']} 处分歧。由协调人生成分歧清单，交给 C 独立裁决。锁定前请勿查看预测。"
    return (f"已核对 {status['cases']} 份记录，涉及 {status['disputed']} 处分歧。"
            "请人工确认评审独立性，按既定流程锁定后再评分。本次检查未锁定或评分。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Private directory with original packets or with key.json and final returns")
    parser.add_argument("--check-packets", action="store_true",
                        help="Check the original A and B HTML files and sealed coordinator ZIP before handoff")
    parser.add_argument("--zh", action="store_true", help="Print private, actionable Chinese guidance instead of JSON")
    args = parser.parse_args()
    if args.zh and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.check_packets:
        status = check_packets(args.folder)
        print(explain(status) if args.zh else json.dumps(status))
        return 0 if status["state"] == "packets_verified" else 2
    hint = "请检查私有目录内的原始 key.json 是否与本轮匹配。"
    try:
        key = load(args.folder / "key.json")
        validate_key(key, manifest())
        hint = ("请核对终稿文件名和角色，排除重复下载、草稿、链接及不完整或格式异常的回传。"
                "每个文件最多 16 MiB。请保留原件，在独立目录中重新检查。")
        status = inspect(args.folder, key)
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        # Keep private paths, tokens, reviewer names and reasons out of logs.
        print(hint if args.zh else json.dumps({"state":"invalid_material"}))
        return 2
    print(explain(status) if args.zh else json.dumps(status))
    return 0 if status["state"] == "ready_to_lock" else 1


if __name__ == "__main__":
    raise SystemExit(main())
