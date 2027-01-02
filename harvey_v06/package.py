"""Assemble Harvey BioStat Review 0.6.0 offline from a trusted repository checkout.

Run python3 -I harvey_v06/package.py [fresh-output-directory] from the repository.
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
NAME = "Harvey-BioStat-Review-v0.6.0"
PYZ = "Harvey-Review.pyz"
SOURCE_PIN = "704a5b75d63ddad68de642707727efddcf365de010890cb2de55d883aed3871d"
REFERENCE = "82fdf457f59d69319b97514dd029422d9b2093cd3f0a01bce7b5a7b93e91e008"
OVERRIDES = """
README.md
Start-Here.html
OPERATIONS.md
VALIDATION.md
TEST-RESULTS.txt
PILOT.md
src/harvey_console/__init__.py
src/harvey_console/__main__.py
src/harvey_console/identity.py
src/harvey_console/service.py
src/harvey_console/validation.py
src/harvey_console/static/app.js
src/harvey_console/pilot.py
src/harvey_console/recovery.py
src/tests/test_pilot.py
src/tests/enterprise.py
src/tests/acceptance.py
src/tests/rehearsal.py
src/tests/packaged.py
src/tests/browser_smoke.py
src/tests/ui.cjs
""".split()


def assemble():
    previous=HERE.parent / "harvey_v05" / "package.py"
    files=runpy.run_path(str(previous))["sources"]()
    for name in OVERRIDES:
        value=(HERE/name).read_text(encoding="utf-8")
        # Retain the two terminal line breaks used by these files in the distribution.
        if name in {"src/harvey_console/"+key+".py" for key in ("__main__","identity","validation")}:
            value=value.rstrip("\n")+"\n\n"
        files[name]=value.encode()
    sample_hashes=sorted({sha256(v).hexdigest() for k,v in files.items()
                          if k.endswith(".csv") and k.startswith(("examples/","src/harvey_console/core/pilot-"))})
    files["src/harvey_console/sample_hashes.py"]=("KNOWN="+repr(sample_hashes)+"\n").encode()
    return files


def sources():
    files = assemble()
    keys = sorted(files, key=lambda k: tuple(k.split("/")))
    pin = "".join(sha256(files[k]).hexdigest() + "  " + k + "\n" for k in keys)
    if sha256(pin.encode("utf-8")).hexdigest() != SOURCE_PIN:
        raise SystemExit("Source manifest differs from the 0.6.0 distribution. Check the checkout.")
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
        print("Exact match to the v0.6.0 distribution.")
    print("Run:", sys.executable, "-I", dest / PYZ)


if __name__ == "__main__":
    main()
