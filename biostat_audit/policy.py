"""Strict loader for reviewer-supplied JSON policy files."""
import json
from .inputs import read_local
from .waivers import validate_waivers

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
    return load_policy_bytes(read_local(path, POLICY_LIMIT))


def load_policy_bytes(raw):
    """Parse policy JSON from trusted bytes, for example a base-revision blob."""
    if len(raw) > POLICY_LIMIT:
        raise ValueError("Policy file exceeds size limit")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(data, dict):
        raise ValueError("Policy file must contain a JSON object")
    unknown = set(data) - set(KEYS) - {"waivers"}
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
    if "waivers" in data:
        result["waivers"] = validate_waivers(data["waivers"])
    return result
