"""Single offline gate. Browser and public replay are separate checks with their own inputs."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from .packaged import APP,SRC


def main():
    if not __debug__ or sys.flags.optimize or not shutil.which("node"):
        raise SystemExit("Assertions and Node.js are required")
    files=set()
    for row in (APP.parent/"SHA256SUMS").read_text(encoding="utf8").splitlines():
        digest,name=row.split("  ",1)
        path=APP.parent/name
        if (path.is_symlink() or not path.resolve().is_relative_to(APP.parent.resolve())
                or name in files or sha256(path.read_bytes()).hexdigest()!=digest):
            raise SystemExit("Distribution file mismatch")
        files.add(name)
    if not {APP.name,"src/tests/test_pilot.py","src/harvey_console/pilot.py"}<=files:
        raise SystemExit("Manifest incomplete")
    suite=unittest.defaultTestLoader.discover(str(SRC/"tests"),top_level_dir=str(SRC))
    results=unittest.TextTestRunner(verbosity=2).run(suite)
    if not results.wasSuccessful() or results.testsRun<72 or results.skipped:
        raise SystemExit("Regression suite failed, incomplete or skipped")
    subprocess.run(["node","--check","harvey_console/static/app.js"],cwd=SRC,check=True)
    for module in ("packaged","rehearsal","scale"):
        subprocess.run([sys.executable,"-B","-m","tests."+module],cwd=SRC,check=True)
    with tempfile.TemporaryDirectory() as root:
        target=Path(root)/"rebuilt.pyz"
        subprocess.run([sys.executable,"-B","-I",str(SRC/"build.py"),str(target)],check=True)
        if APP.read_bytes()!=target.read_bytes():
            raise SystemExit("Rebuild differs from package")
    print("Local checks completed. Enterprise acceptance remains external.")


if __name__=="__main__":
    main()
