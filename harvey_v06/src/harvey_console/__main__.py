"""Launcher and offline verification commands."""
import argparse
from hashlib import sha256
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import webbrowser
from zipfile import BadZipFile
from . import VERSION, store, validation, ledger, readiness, pilot, recovery
from .service import App
from .server import Local
from .identity import Gateway
from .transfer import Archive


def main():
    # Redirected receipts must be UTF-8 even on Windows with an ANSI code page.
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    if sys.version_info < (3,10):
        raise SystemExit("需要 Python 3.10 或更高版本")
    parser=argparse.ArgumentParser(allow_abbrev=False,description="Harvey BioStat Review · 采购复核")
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
    group.add_argument("--restore-drill",type=Path,help="摘要核对并在隔离副本演练恢复")
    group.add_argument("--pilot-init",type=Path,help="从停机快照建立新的验收材料目录")
    group.add_argument("--pilot-review",type=Path,help="核查试点证据与当前库，--out 可选导出 HTML")
    group.add_argument("--register",type=Path,help="基于证据包生成盲评样本")
    group.add_argument("--score",type=Path,help="已登记的 sealed.json")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--labels",type=Path)
    parser.add_argument("--pin")
    parser.add_argument("--digest",help="由独立保管的完整备份或证据包 SHA-256")
    parser.add_argument("--precision",type=int)
    parser.add_argument("--recall",type=int)
    args=parser.parse_args()
    os.umask(0o077)
    if args.restore_drill:
        if not args.archive or not args.digest:
            parser.error("--restore-drill 需要 --archive 与 --digest")
        result=recovery.drill(args.restore_drill,args.digest,Archive(args.archive))
        raw=json.dumps(result,ensure_ascii=False,indent=2)
        if args.out:
            with args.out.open("x",encoding="utf8") as out:
                out.write(raw+"\n")
        print(raw)
        return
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
    folder=(args.data or Path.home()/".harvey-biostat-v06").expanduser().resolve()
    path=folder/"review.sqlite3"
    archive=Archive(args.archive,args.interval) if args.archive else None
    if archive and (archive.path==folder or archive.path.is_relative_to(folder)):
        raise ValueError("归档目录应独立于数据库目录")
    if path.is_symlink():
        raise ValueError("拒绝数据库软链接")
    if args.backup:
        print(json.dumps(recovery.backup(path,args.backup,archive)))
        return
    if args.verify or args.preflight or args.pilot_init or args.pilot_review:
        with closing(recovery.connect(path)) as db:
            db.execute("BEGIN")
            recovery.needs_vault(db,archive)
            if args.pilot_init or args.pilot_review:
                state=pilot.summary(db,archive,gateway=Gateway(args.enterprise) if args.enterprise else None)
                if args.pilot_init:
                    print(json.dumps(pilot.initialize(state,args.pilot_init)))
                    return
                result=pilot.review(db,state,args.pilot_review,args.pin)
                if args.out:
                    with args.out.open("x",encoding="utf-8") as out:
                        out.write(pilot.html(result))
                print(json.dumps(result,ensure_ascii=False))
                raise SystemExit(0 if result["status"]=="ready_for_review" else 1)
            if args.preflight:
                result=readiness.preflight(db,archive)
                print(json.dumps(result,ensure_ascii=False))
                raise SystemExit(0 if result["status"]=="checks_clear" else 1)
            state=store.verify(db)
            if archive:
                old=archive.check(db,required=True)
                print("已核对独立归档",old["count"],old["head"])
            print(json.dumps(state))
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
    except (OSError,ValueError,sqlite3.Error,KeyError,TypeError,IndexError,BadZipFile,AttributeError,RecursionError) as exc:
        print(str(exc),file=sys.stderr)
        raise SystemExit(2 if any(s.split("=")[0] in {"--preflight","--pilot-review","--pilot-init","--restore-drill"} for s in sys.argv) else 1)
