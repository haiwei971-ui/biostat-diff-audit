"""Verify the preregistered checkout before opening the new data."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FREEZE = "1fd2afbba6c705d1dcfec0aac32d0cb36888faefe83375cb45d779e9439558b4"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def prior():
    raw = (HERE / "freeze.json").read_bytes()
    require(digest(raw) == FREEZE, "Freeze has changed")
    lock = json.loads(raw)
    expected = {name for name in lock["files"] if name.startswith("biostat_audit/")}
    current = {str(path.relative_to(ROOT)) for path in (ROOT / "biostat_audit").rglob("*.py")}
    require(expected == current, "Scanner inventory has changed")
    for name, sha in lock["files"].items():
        path = ROOT / name
        require(not path.is_symlink() and digest(path.read_bytes()) == sha, "Frozen file changed: " + name)
    return lock


def check():
    lock = prior()
    data = (HERE / "selection.json").read_bytes()
    require(digest(data) == "05ea4031e57edb86bebe733e36b91405756c65ce2067a236f3f3d3189e7d14e8",
            "Selection changed")
    selected = json.loads(data)
    require(selected["freeze_sha256"] == FREEZE, "Unexpected selection basis")
    require(selected["cases"] == selected["unique_commits"] == selected["unique_bodies"] == 50,
            "Broken denominator")
    groups = selected["selection"]
    require([x["project"] for x in groups] == lock["candidates"][:len(groups)], "Invalid project order")
    require(len({x["repository_id"] for x in groups if x["outcome"] == "retained"}) == 5,
            "Incomplete project groups")
    return selected


if __name__ == "__main__":
    print("Frozen files verified. Selected cases", check()["cases"])
