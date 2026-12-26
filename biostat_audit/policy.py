"""Strict loader for reviewer-supplied JSON policy files."""
import json
from pathlib import Path

POLICY_LIMIT = 65_536
KEYS = {
    "protected_roots": "roots",
    "frames": "frames",
    "denominators": "denominators",
    "columns": "columns",
    "filters": "filters",
    "windows": "windows",
}


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate policy key")
        obj[key] = value
    return obj


def load_policy(path):
    """Read a small UTF-8 JSON object mapping policy names to non-empty string lists."""
    with Path(path).open("rb") as stream:
        raw = stream.read(POLICY_LIMIT + 1)
    if len(raw) > POLICY_LIMIT:
        raise ValueError("Policy file exceeds size limit")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(data, dict):
        raise ValueError("Policy file must contain a JSON object")
    unknown = set(data) - set(KEYS)
    if unknown:
        raise ValueError("Unknown policy keys: " + ", ".join(sorted(unknown)))
    result = {}
    for key, target in KEYS.items():
        if key not in data:
            continue
        values = data[key]
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError(f"Policy key '{key}' must be a non-empty list of strings")
        result[target] = tuple(values)
    return result
