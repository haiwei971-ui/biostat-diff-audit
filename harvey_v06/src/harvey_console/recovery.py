"""Point-in-time backup and independent recovery drill. Never activate a restored database."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

from . import store, readiness, VERSION
from .ledger import fingerprint


def require(ok, message):
    if not ok:
        raise ValueError(message)


def connect(path, writable=False):
    path=Path(path)
    require(not path.is_symlink() and path.is_file(),"需要现有数据库文件")
    db=sqlite3.connect(path.resolve().as_uri()+("?mode=rw" if writable else "?mode=ro"),
                       uri=True,timeout=20,isolation_level=None)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    if not writable:
        db.execute("PRAGMA query_only=ON")
    return db


def binding(db):
    return json.loads(db.execute("SELECT scope FROM workspace WHERE id=1").fetchone()[0])


def needs_vault(db,archive):
    if not archive:
        require(binding(db)["mode"]!="gateway" and not db.execute("SELECT 1 FROM archive_receipt").fetchone(),
                "企业工作区或已有归档回执的库必须指定原 --archive 目录")


def file_hash(path):
    h=sha256()
    with path.open("rb") as f:
        for data in iter(lambda:f.read(1<<20),b""):
            h.update(data)
    return h.hexdigest()


def inspect(db,archive):
    require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","数据库完整性检查未通过")
    require(db.execute("SELECT count(*) FROM sessions").fetchone()[0]==0,"备份中仍有登录会话")
    state=readiness.preflight(db,archive)
    if archive:
        require(state["archived_events"]==state["audit"]["count"]>0,"归档与备份不在同一审计位置")
        receipt=db.execute("SELECT count,head FROM archive_receipt WHERE id=1").fetchone()
        require(receipt and dict(receipt)==state["audit"],"独立回执与备份不符")
    return dict(audit=state["audit"],workspace=fingerprint(binding(db)),
                active_batches=len(state["checks"]),portfolio=fingerprint(state["checks"]),
                held_batches=sum(not c["clear"] for c in state["checks"]),
                sessions=0,approval=None)


def backup(path,dest,archive):
    require(not dest.exists() and not dest.is_symlink() and dest.parent.is_dir(),"请使用存在的目录及未占用的新备份文件名")
    require(not archive or not dest.resolve().is_relative_to(archive.path),"数据库备份请与归档分开保管")
    with tempfile.TemporaryDirectory(dir=dest.parent) as work, closing(connect(path,True)) as db:
        temp=Path(work)/"snapshot.sqlite3"
        db.execute("BEGIN IMMEDIATE")
        needs_vault(db,archive)
        if archive:
            archive.check(db)
        before=store.verify(db)
        # Log the attempt, not a claim of success. Publication is attested by the returned receipt.
        requested=store.record(db,"local","os","backup_request",detail=before)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        if archive:
            archive.flush(db)
        db.commit()
        # Reserve the writer while the second, read-only connection captures the committed bytes.
        db.execute("BEGIN IMMEDIATE")
        head=store.verify(db)
        if archive:
            mark=archive.check(db,required=True)
            require(mark["count"]==head["count"],"出现并发变更，请停止业务后重做备份")
        with closing(connect(path)) as source, closing(store.connect(temp)) as target:
            source.backup(target)
            target.execute("PRAGMA secure_delete=ON")
            target.execute("DELETE FROM sessions")
            target.execute("VACUUM")
            check=inspect(target,archive)
            require(check["audit"]==head,"快照事件与源库不一致")
        digest=file_hash(temp)
        os.link(temp,dest)
    return dict(**check,request=requested["seq"],sha256=digest,archived=bool(archive),
                version=VERSION,status="backup_created")


def drill(source,digest,archive):
    """Work on private temporary bytes, including a full integrity check and live receipt comparison."""
    start=time.monotonic()
    require(archive and re.fullmatch("[0-9a-f]{64}",digest or ""),"恢复演练须指定 --archive 和独立保管的 --digest")
    require(not source.is_symlink() and source.is_file(),"备份必须是独立的普通文件")
    require(not any(Path(str(source)+s).exists() for s in ("-wal","-journal","-shm")),"请提供独立备份，不要使用活动数据库")
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/"review.sqlite3"
        h=sha256()
        with source.open("rb") as stream,path.open("xb") as out:
            for block in iter(lambda:stream.read(1<<20),b""):
                h.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        require(h.hexdigest()==digest and file_hash(path)==digest,"副本与独立备份摘要不符")
        with closing(connect(path)) as db:
            db.execute("BEGIN")
            summary=inspect(db,archive)
    return dict(**summary,version=VERSION,status="drill_verified",sha256=digest,
                checked_at=store.utc(),elapsed_ms=round((time.monotonic()-start)*1000))
