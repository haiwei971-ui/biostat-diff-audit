"""Build the v0.4 pilot from reviewed repository sources, entirely offline.

Usage from a trusted checkout: python3 -I harvey_v04/package.py [new-output-dir]
Only the listed items are included. No local database or user export is read.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "harvey_review"
NAME = "Harvey-BioStat-Review-v0.4.0-beta.1"
PYZ = "Harvey-Review.pyz"
CORE = "src/harvey_console/core/"
REFERENCE = "837abe78b40043c7d17d0f2b3fd61d59b706e28aa0e324f4f3dddfe53451bd76"
FILES = """
README.md Start-Here.html Start-Mac.command Start-Windows.cmd TEST-RESULTS.txt VALIDATION.md
src/build.py
src/harvey_console/__init__.py
src/harvey_console/__main__.py
src/harvey_console/store.py
src/harvey_console/importer.py
src/harvey_console/evidence.py
src/harvey_console/service.py
src/harvey_console/server.py
src/harvey_console/core/dual.py
src/harvey_console/core/tables.py
src/harvey_console/core/worklist.py
src/harvey_console/static/index.html
src/harvey_console/static/app.js
src/harvey_console/static/app.css
src/tests/fixtures.py
src/tests/packaged.py
src/tests/scale.py
src/tests/test_import.py
src/tests/test_service.py
src/tests/ui.cjs
""".split()
SHARED = "analytics.py erp.py matching.py management.py purchasing.py".split()


def normalized(path):
    # Normalize checkouts with CRLF and web editors that add a final newline.
    text = path.read_text(encoding="utf-8-sig").rstrip("\n")
    if path.name != "Start-Here.html":
        text += "\n"
    if path.suffix == ".cmd":
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8")


def sources():
    items = {k: normalized(HERE / k) for k in FILES}
    items["LICENSE"] = normalized(HERE.parent / "LICENSE")
    items[CORE + "__init__.py"] = items["src/tests/__init__.py"] = b""
    for name in SHARED:
        items[CORE + name] = normalized(BASE / name)
    for role in ("orders", "receipts", "invoices"):
        name = role + ".csv"
        pilot = "pilot-" + name
        raw = normalized(BASE / pilot)
        items[CORE + pilot] = raw
        header, sep, rows = raw.partition(b"\n")
        items["examples/custom/" + name] = (
            b"\xef\xbb\xbf" + header.replace(b"supplier_id", "往来单位键".encode()) + sep + rows)
        for profile in ("sap", "oracle"):
            key = "examples/" + profile + "/" + name
            items[key] = normalized(BASE / key)
    return items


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
        print("Exact match to the v0.4.0-beta.1 pilot archive.")
    print("Run:", sys.executable, "-I", dest / PYZ)


if __name__ == "__main__":
    main()
