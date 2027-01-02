import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import webbrowser
from . import VERSION, store
from .service import App
from .server import Local


def main():
    if sys.version_info < (3,10):
        raise SystemExit("需要 Python 3.10 或更高版本")
    parser=argparse.ArgumentParser(description="Harvey BioStat Review · 本机采购复核")
    parser.add_argument("--version",action="version",version=VERSION)
    parser.add_argument("--data",type=Path,default=Path.home()/".harvey-biostat-v04")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--no-browser",action="store_true")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--verify",action="store_true",help="校验本机审计链")
    group.add_argument("--verify-file",type=Path,help="校验审计导出文件")
    group.add_argument("--backup",type=Path,help="备份到新建的 SQLite 文件")
    args=parser.parse_args()
    os.umask(0o077)
    if args.verify_file:
        saved=json.loads(args.verify_file.read_bytes())
        state=store.validate(saved["events"])
        if any(state[k]!=saved[k] for k in state):
            raise ValueError("校验不一致")
        print(json.dumps(state))
        return
    folder=args.data.expanduser().resolve()
    path=folder/"review.sqlite3"
    if path.is_symlink():
        raise ValueError("拒绝数据库软链接")
    if args.backup or args.verify:
        if not path.is_file():
            raise ValueError("找不到本机数据库")
        with closing(store.connect(path)) as db:
            print(json.dumps(store.verify(db)))
            if args.backup:
                args.backup.touch(mode=0o600,exist_ok=False)
                with closing(store.connect(args.backup)) as dest:
                    db.backup(dest)
                    dest.execute("DELETE FROM sessions")
                    state=store.verify(dest)
                db.execute("BEGIN IMMEDIATE")
                store.record(db,"local","os","backup",detail=state)
                db.commit()
                print("已创建备份",args.backup)
        return
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if os.name=="posix" and folder.stat().st_mode & 0o077:
        raise ValueError("请选用仅当前用户可读写的独立数据目录")
    app=App(path)
    with Local(app,args.port) as server:
        with closing(store.connect(path)) as db:
            db.execute("BEGIN IMMEDIATE")
            removed=db.execute("DELETE FROM sessions").rowcount
            if removed:
                store.record(db,"local","os","restart",detail={"revoked":removed})
            db.commit()
        url=server.origin+"/"
        if app.bootstrap:
            url+="#setup="+app.bootstrap
            print("首次初始化链接 15 分钟内有效，请勿分享或截图。")
        print("Harvey BioStat Review",VERSION,"\n",url,flush=True)
        print("数据目录",folder,"\n使用 Ctrl+C 停止服务。",flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止。")


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,sqlite3.Error) as exc:
        raise SystemExit(str(exc))
