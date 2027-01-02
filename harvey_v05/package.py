"""Assemble Harvey BioStat Review 0.5.0 offline from a trusted repository checkout.

Run python3 -I harvey_v05/package.py [fresh-output-directory] from the repository.
Reuses the earlier release's allowlisted source files, never any local database.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
NAME = "Harvey-BioStat-Review-v0.5.0"
PYZ = "Harvey-Review.pyz"
SOURCE_PIN = "822b04f34e1a65769562e940cf9303bd8619691179e0b9148bebb5e9e7461391"
REFERENCE = "2fe9db373524d2c2c69b31cc2072533128683094883012dac7c8ab0f1002b2b6"
OVERRIDES = """
OPERATIONS.md
README.md
Start-Here.html
TEST-RESULTS.txt
VALIDATION.md
examples/drop/manifest.json
examples/gateway.example.json
examples/people.example.json
examples/scope.json
requirements-enterprise.txt
src/harvey_console/__init__.py
src/harvey_console/__main__.py
src/harvey_console/core/management.py
src/harvey_console/evidence.py
src/harvey_console/flow.py
src/harvey_console/identity.py
src/harvey_console/importer.py
src/harvey_console/ledger.py
src/harvey_console/server.py
src/harvey_console/service.py
src/harvey_console/static/app.js
src/harvey_console/store.py
src/harvey_console/transfer.py
src/harvey_console/validation.py
src/tests/packaged.py
src/tests/test_ops.py
src/tests/test_v5.py
src/tests/ui.cjs
""".split()
# Match the published source bytes even when an editor trims trailing blank lines.
EXTRA_LF = set("""
src/harvey_console/__main__.py
src/harvey_console/flow.py
src/harvey_console/identity.py
src/harvey_console/ledger.py
src/harvey_console/transfer.py
src/harvey_console/validation.py
src/tests/test_ops.py
src/tests/test_v5.py
""".split())


def content(key):
    text = (HERE / key).read_text(encoding="utf-8-sig").rstrip("\n")
    if key == "README.md":
        # The repository has an extra section on building the downloadable bundle.
        before, _, extra = text.partition("<!-- repo:start -->\n")
        _, sep, after = extra.partition("<!-- repo:end -->\n")
        if not sep:
            raise SystemExit("README build section missing")
        text = before + after
    if key != "Start-Here.html":
        text += "\n\n" if key in EXTRA_LF else "\n"
    return text.encode("utf-8")


def sources():
    earlier = HERE.parent / "harvey_v04" / "package.py"
    if not earlier.is_file():
        raise SystemExit("Check out the entire 0.5 branch, including harvey_v04 and harvey_review.")
    files = runpy.run_path(str(earlier))["sources"]()
    files.update({k: content(k) for k in OVERRIDES})
    # Create the ERP drop from the tracked, synthetic SAP data and verify the manifest.
    manifest = json.loads(files["examples/drop/manifest.json"])
    for name in ("orders", "receipts", "invoices"):
        lines = files["examples/sap/" + name + ".csv"].splitlines()
        raw = b"BUKRS," + lines[0] + b"\n" + b"".join(b"LOCAL," + row + b"\n" for row in lines[1:])
        if sha256(raw).hexdigest() != manifest["files"][name]["sha256"]:
            raise SystemExit("ERP example mismatch: " + name)
        files["examples/drop/" + name + ".csv"] = raw
    keys = sorted(files, key=lambda k: tuple(k.split("/")))
    pin = "".join(sha256(files[k]).hexdigest() + "  " + k + "\n" for k in keys)
    if sha256(pin.encode("utf-8")).hexdigest() != SOURCE_PIN:
        raise SystemExit("Source manifest differs from the 0.5.0 distribution. Check the checkout.")
    return files


def main():
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path(NAME))
    args = parser.parse_args()
    dest = args.output.expanduser().resolve()
    archive = dest.with_name(dest.name + ".zip")
    if dest.exists() or archive.exists() or dest.is_symlink() or archive.is_symlink():
        raise SystemExit("Choose a new directory and ZIP path. Nothing overwritten.")
    items = sources()
    dest.mkdir(parents=True)
    for name, data in items.items():
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    (dest / "Start-Mac.command").chmod(0o755)
    subprocess.run([sys.executable, "-I", str(dest / "src/build.py")], check=True)
    items[PYZ] = (dest / PYZ).read_bytes()
    # Match the distribution's path-component sort, independent of host OS.
    keys = sorted(items, key=lambda k: tuple(k.split("/")))
    manifest = "".join(sha256(items[k]).hexdigest() + "  " + k + "\n" for k in keys)
    items["SHA256SUMS"] = manifest.encode("utf-8")
    (dest / "SHA256SUMS").write_bytes(items["SHA256SUMS"])
    with ZipFile(archive, "x") as z:
        for k in keys + ["SHA256SUMS"]:
            info = ZipInfo(NAME + "/" + k, date_time=(2027, 1, 2, 9, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if k.endswith(".command") else 0o100644) << 16
            z.writestr(info, items[k], compress_type=ZIP_DEFLATED)
    actual = sha256(archive.read_bytes()).hexdigest()
    print(actual, archive.name)
    if actual != REFERENCE:
        print("Different archive digest. Check source revisions and compression versions before distribution.")
    else:
        print("Exact match to the v0.5.0 distribution.")
    print("Run:", sys.executable, "-I", dest / PYZ)


if __name__ == "__main__":
    main()
