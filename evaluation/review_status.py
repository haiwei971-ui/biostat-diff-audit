"""Check private review returns without opening predictions or printing vote contents."""
import argparse
import json
from pathlib import Path

from .blind1000 import manifest
from .human1000 import ballot, reconcile, validate_key


def unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate field")
        result[name] = value
    return result


def invalid_number(_):
    raise ValueError("Invalid number")


def load(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=unique, parse_constant=invalid_number)


def inspect(folder, key):
    """Only completed returns count. Never modify the ballots, locks or dispute set."""
    ballots = {}
    for role in "ABC":
        file = folder / f"Harvey-1000-{role}-final.json"
        try:
            data = load(file)
        except FileNotFoundError:
            continue
        if not isinstance(data["reviewer"], str) or not data["reviewer"].strip():
            raise ValueError("Missing reviewer")
        if not isinstance(data["decisions"], list):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Private directory containing key.json and final returns")
    args = parser.parse_args()
    try:
        key = load(args.folder / "key.json")
        validate_key(key, manifest())
        status = inspect(args.folder, key)
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        # Keep private paths, tokens, reviewer names and reasons out of logs.
        print(json.dumps({"state":"invalid_material"}))
        return 2
    print(json.dumps(status))
    return 0 if status["state"] == "ready_to_lock" else 1


if __name__ == "__main__":
    raise SystemExit(main())
