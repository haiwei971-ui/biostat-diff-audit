"""Create a reproducible application using only local package resources."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

root=Path(__file__).resolve().parent
target=Path(sys.argv[1]) if len(sys.argv)>1 else root.parent/"Harvey-Review.pyz"
app={"__main__.py":b'from runpy import run_module\nrun_module("harvey_console",run_name="__main__")\n',
     "LICENSE":(root.parent/"LICENSE").read_bytes()}
for p in (root/"harvey_console").rglob("*"):
    if p.is_file() and p.suffix in (".py",".js",".html",".css",".csv"):
        app[p.relative_to(root).as_posix()]=p.read_bytes()
with ZipFile(target,"x") as z:
    for k,v in sorted(app.items()):
        item=ZipInfo(k)
        item.create_system=3
        item.external_attr=0o100644<<16
        z.writestr(item,v,compress_type=ZIP_DEFLATED)
print(sha256(target.read_bytes()).hexdigest(),target.name)
