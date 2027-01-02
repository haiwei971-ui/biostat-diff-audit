"""Build a deterministic Python zipapp from trusted sources, without downloading or importing them."""
import hashlib
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
# https://github.com/haiwei971-ui/ai-diff-audit/tree/ff78660a1a12a25b718b601658b084ee09aac3bc
PIN = {
    "ai_diff_audit/__init__.py": "616d97055ee5679ecd99b3686c0ea94fff291a2d4e439843a793370351dc49ef",
    "ai_diff_audit/cli.py": "2665cbbd1d34f5067159229e7b142d114a7df277ffd57e3cecd694cc57043052",
    "ai_diff_audit/python_checks.py": "d184a5542ed5b7e216d54156352c89f6beb40831e23bc2e89c424f20661140cc",
    "LICENSE": "6bee7f35c224544db360b9e76c998296cc36f0efd74168290c2e4fdd8d679471",
}


def build(peer, target):
    items = {"__main__.py": b"from harvey_review.__main__ import main\nraise SystemExit(main())\n",
             "LICENSE": (ROOT/"LICENSE").read_bytes()}
    for name, pin in PIN.items():
        data = (peer / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != pin:
            raise ValueError("Expected exact AI Diff Audit v1.7.0 source bytes")
        items[name if name != "LICENSE" else "ai_diff_audit/LICENSE"] = data
    for p in sorted((ROOT/"biostat_audit").glob("*.py")):
        items["biostat_audit/" + p.name] = p.read_bytes()
    for name in ("__init__.py", "__main__.py", "purchasing.py", "worklist.py", "test_delta.py",
                 "workbench.html", "example.diff", "purchases.csv", "tables.py", "matching.py",
                 "analytics.py", "dual.py", "erp.py", "management.py",
                 "pilot-orders.csv", "pilot-receipts.csv", "pilot-invoices.csv", "picker.py", "orders.csv", "receipts.csv", "invoices.csv"):
        items["harvey_review/" + name] = (ROOT/"harvey_review"/name).read_bytes()
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        for name, data in sorted(items.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=ZIP_DEFLATED)
    data = archive.getvalue()
    with target.open("xb") as fp:
        fp.write(data)
    print(hashlib.sha256(data).hexdigest(), target.name)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python3 -I harvey_review/build.py AI_DIFF_AUDIT_DIR NEW.pyz")
    build(Path(sys.argv[1]), Path(sys.argv[2]))
