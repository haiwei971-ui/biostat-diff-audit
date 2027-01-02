"""Launcher and offline verification commands."""
import argparse
from hashlib import sha256
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import webbrowser
from zipfile import BadZipFile
from . import VERSION, store, validation, ledger, readiness
from .service import App
from .server import Local
from .identity import Gateway
from .transfer import Archive


def main():
    if sys.version_info < (3,10):
        raise SystemExit("需要 Python 3.10 或更高版本")
    parser=argparse.ArgumentParser(description="Harvey BioStat Review · 采购复核")
    parser.add_argument("--version",action="version",version=VERSION)
    parser.add_argument("--data",type=Path)
    parser.add_argument("--port",type=int,default=8766)
    parser.add_argument("--no-demo",action="store_true",help="首次本地初始化不写入示例")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--scope",type=Path,help="本地法人及采购组织配置 JSON")
    parser.add_argument("--enterprise",type=Path,help="启用仅企业网关身份模式")
    parser.add_argument("--archive",type=Path,help="独立、预先创建的归档目录")
    parser.add_argument("--interval",type=int,default=300)
    parser.add_argument("--drop",type=Path,help="只读 ERP 交付目录")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--preflight",action="store_true",help="只读核查批次与归档，退出码 0 通过、1 待处理、2 失败")
    group.add_argument("--verify",action="store_true")
    group.add_argument("--verify-file",type=Path)
    group.add_argument("--verify-bundle",type=Path)
    group.add_argument("--backup",type=Path)
    group.add_argument("--register",type=Path,help="基于证据包生成盲评样本")
    group.add_argument("--score",type=Path,help="已登记的 sealed.json")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--labels",type=Path)
    parser.add_argument("--pin")
    parser.add_argument("--digest",help="由独立审计日志取得的完整证据包 SHA-256")
    parser.add_argument("--precision",type=int)
    parser.add_argument("--recall",type=int)
    args=parser.parse_args()
    os.umask(0o077)
    if args.digest:
        bundle=args.verify_bundle or args.register
        if not bundle:
            parser.error("--digest 须配合 --verify-bundle 或 --register")
        h=sha256()
        with bundle.open("rb") as stream:
            for block in iter(lambda: stream.read(1024*1024),b""):
                h.update(block)
        if h.hexdigest()!=args.digest:
            raise ValueError("完整证据包与外部导出摘要不匹配")
    if args.register:
        if args.precision is None or args.recall is None or not args.out:
            parser.error("请指定 --precision 和 --recall 百分比以及 --out 新目录")
        print(validation.register(args.register,args.out,args.precision,args.recall))
        return
    if args.score:
        if not args.labels or not args.pin:
            parser.error("请指定 --labels 标注文件及 --pin 预登记摘要")
        result=validation.evaluate(args.score,args.labels,args.pin)
        data=json.dumps(result,ensure_ascii=False,indent=2)
        if args.out:
            with args.out.open("x",encoding="utf-8") as f:
                f.write(data)
        else:
            print(data)
        return
    if args.verify_bundle:
        batch,_=validation.verify_bundle(args.verify_bundle)
        if args.pin and args.pin!=batch["pin"]:
            raise ValueError("外部批次摘要不匹配")
        print(batch["pin"])
        return
    if args.verify_file:
        saved=json.loads(args.verify_file.read_bytes())
        state=store.validate(saved["events"])
        if not state["count"] or any(state[k]!=saved[k] for k in state) or (args.pin and args.pin!=state["head"]):
            raise ValueError("校验不一致")
        print(json.dumps(state))
        return
    if args.enterprise and (args.scope or not args.data or not args.archive):
        parser.error("企业模式需指定独立 --data 与 --archive，工作区从身份配置读取")
    if args.interval<10:
        parser.error("归档间隔至少 10 秒")
    folder=(args.data or Path.home()/".harvey-biostat-v051").expanduser().resolve()
    path=folder/"review.sqlite3"
    archive=Archive(args.archive,args.interval) if args.archive else None
    if archive and (archive.path==folder or archive.path.is_relative_to(folder)):
        raise ValueError("归档目录应独立于数据库目录")
    if path.is_symlink():
        raise ValueError("拒绝数据库软链接")
    if args.backup or args.verify or args.preflight:
        if not path.is_file():
            raise ValueError("找不到本机数据库")
        with closing(sqlite3.connect(path.as_uri()+("?mode=rw" if args.backup else "?mode=ro"),
                                     uri=True,timeout=20,isolation_level=None)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            if not args.backup:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if not archive and db.execute("SELECT 1 FROM archive_receipt").fetchone():
                raise ValueError("该数据库已有独立归档，请提供原 --archive 目录")
            if args.preflight:
                result=readiness.preflight(db,archive)
                print(json.dumps(result,ensure_ascii=False))
                raise SystemExit(0 if result["status"]=="checks_clear" else 1)
            state=store.verify(db)
            print(json.dumps(state))
            if archive:
                old=archive.check(db,required=True)
                print("已核对独立归档",old["count"],old["head"])
            if args.backup:
                # Publish only a verified, session-free copy of this exact read snapshot.
                with tempfile.TemporaryDirectory(dir=args.backup.parent) as private:
                    temp=Path(private)/"backup.sqlite3"
                    with closing(store.connect(temp)) as dest:
                        db.backup(dest)
                        dest.execute("PRAGMA secure_delete=ON")
                        dest.execute("DELETE FROM sessions")
                        if store.verify(dest)!=state or dest.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                            raise ValueError("备份校验失败")
                    db.commit()
                    os.link(temp,args.backup)
                db.execute("BEGIN IMMEDIATE")
                store.record(db,"local","os","backup",detail=state)
                db.commit()
                print("已创建备份",args.backup)
        return
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if os.name=="posix" and folder.stat().st_mode & 0o077:
        raise ValueError("请选用仅服务账号可访问的独立数据目录")
    identity=Gateway(args.enterprise) if args.enterprise else None
    scope=json.loads(args.scope.read_bytes()) if args.scope else ledger.DEFAULT_SCOPE
    app=App(path,scope=scope,identity=identity,archive=archive,drop=args.drop,seed_demo=not args.no_demo)
    with Local(app,args.port) as server:
        with closing(store.connect(path)) as db:
            if archive:
                archive.check(db)
            db.execute("BEGIN IMMEDIATE")
            removed=db.execute("DELETE FROM sessions").rowcount
            if removed:
                store.record(db,"local","os","restart",detail={"revoked":removed})
            db.commit()
        if archive:
            archive.start(path)
        url=server.origin+"/"
        if app.bootstrap:
            url+="#setup="+app.bootstrap
            print("首次初始化链接 15 分钟内有效，请勿分享或截图。")
        print("Harvey BioStat Review",VERSION,"\n",url,flush=True)
        print("数据目录",folder,"\n使用 Ctrl+C 停止服务。",flush=True)
        if not args.no_browser and not identity:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止。")
        finally:
            server.server_close()
            if archive:
                archive.close(path)


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,sqlite3.Error,KeyError,TypeError,IndexError,BadZipFile) as exc:
        print(str(exc),file=sys.stderr)
        raise SystemExit(2 if "--preflight" in sys.argv else 1)

