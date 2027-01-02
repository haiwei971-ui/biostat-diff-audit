"""Read-only ERP drop adapter and independent, versioned audit checkpoints."""
from contextlib import closing
from pathlib import Path
import base64
import json
import os
import re
import threading
import time
from hashlib import sha256

from . import ledger,store
from .core.tables import LAYOUT,MAX_FILE,TableError
from .core.worklist import canonical,unique


def bounded(path,limit):
    if path.is_symlink() or not path.is_file():
        raise TableError("交付目录中需要普通文件，不能使用链接")
    with path.open("rb") as f:
        value=f.read(limit+1)
    if not 0<len(value)<=limit:
        raise TableError("交付文件超出大小限制或为空")
    return value


def read_delivery(folder,p,scope):
    """A local, read-only mount. Producer publishes the manifest last."""
    body=bounded(folder/"manifest.json",256000)
    doc=json.loads(body,object_pairs_hook=unique)
    ledger.ensure(doc.get("scope")==scope and doc.get("schema")=="harvey-erp-drop/1","交付清单工作区或格式不匹配")
    ledger.ensure(set(doc["files"])==set(LAYOUT),"交付清单须包含订单、收货和发票")
    data={k:doc[k] for k in ("label","profile","cutoff","context","control")}
    for key in ("mapping","comma","rules"):
        if key in doc:
            data[key]=doc[key]
    files={}
    for k,f in doc["files"].items():
        fmt=f["format"]
        ledger.ensure(fmt in ["csv","xlsx","tsv"],"交付清单文件格式错误")
        raw=bounded(folder/(k+"."+fmt),MAX_FILE)
        ledger.ensure(sha256(raw).hexdigest()==f["sha256"],f"{k} · 交付摘要不一致，等待完整交付后重试")
        files[k]={"data":base64.b64encode(raw).decode(),"format":fmt}
    ledger.ensure(bounded(folder/"manifest.json",256000)==body,"交付清单在读取期间改变")
    data["uploads"]=files
    if "mapping" not in data:
        from .importer import ingest
        hints=ingest(data,preview=True)
        data["mapping"]={k:r["hints"] for k,r in hints.items()}
    for k in ("pin","parent","confirmed","reason","prior"):
        if k in p:
            data[k]=p[k]
    return data


def table_mark(db,table,limit=None):
    last=db.execute(f"SELECT COALESCE(MAX(rowid),0) FROM {table}").fetchone()[0] if limit is None else limit
    h=sha256()
    for row in db.execute(f"SELECT rowid,* FROM {table} WHERE rowid<=? ORDER BY rowid",(last,)):
        h.update(canonical(list(row)))
        h.update(b"\n")
    return {"through":last,"digest":h.hexdigest()}


def anchor(db):
    state=store.verify(db)
    state["scope"]=ledger.fingerprint(json.loads(db.execute("SELECT scope FROM workspace").fetchone()[0]))
    state["tables"]={t:table_mark(db,t) for t in store.IMMUTABLE if t not in ("workspace","events")}
    return state


def validate_anchor(db,old):
    item=db.execute("SELECT hash FROM events WHERE seq=?",(old["count"],)).fetchone()
    scope=ledger.fingerprint(json.loads(db.execute("SELECT scope FROM workspace").fetchone()[0]))
    if scope!=old["scope"] or not item or item[0]!=old["head"]:
        raise ValueError("检测到审计记录缺失、工作区不符或旧库回滚")
    names=set(store.IMMUTABLE)-{"workspace","events"}
    if set(old["tables"])!=names:
        raise ValueError("审计锚点缺少数据表")
    for name,mark in old["tables"].items():
        if mark!=table_mark(db,name,mark["through"]):
            raise ValueError("已归档的业务记录与本机不符")


class Archive:
    def __init__(self,folder,interval=300):
        self.path=Path(folder).resolve()
        self.interval=interval
        self.last=None
        self.error=None
        self.healthy_at=time.monotonic()
        self.stop=threading.Event()

    def guard(self,db):
        # Do not emit a checkpoint from inside a business transaction.
        try:
            if self.error or time.monotonic()-self.healthy_at > 2*self.interval+10:
                raise ValueError("等待重新归档")
            self.check(db)
        except Exception:
            self.error="归档异常或超时，已暂停业务写入。请检查归档并重试。"
            raise

    def status(self):
        return {"last":self.last,"error":self.error,"seconds":self.interval}

    def check(self,db,required=False):
        if not self.path.is_dir():
            raise OSError("独立归档目录不可用")
        files=sorted(self.path.glob("anchor-*.json"))
        receipt=db.execute("SELECT count,head FROM archive_receipt WHERE id=1").fetchone()
        if not files:
            if required or receipt:
                raise ValueError("未找到独立归档凭据")
            return None
        latest=files[-1]
        raw=bounded(latest,1_000_000)
        old=json.loads(raw,object_pairs_hook=unique)
        if latest.name!=self.name(old,raw):
            raise ValueError("独立归档文件校验失败")
        if receipt and (old["count"]<receipt["count"] or
                        (old["count"]==receipt["count"] and old["head"]!=receipt["head"])):
            raise ValueError("独立归档缺少最新回执")
        validate_anchor(db,old)
        # A prefix is enough only when there are newer audit events.
        if not db.execute("SELECT 1 FROM events WHERE seq>?",(old["count"],)).fetchone():
            if old!=anchor(db):
                raise ValueError("当前业务记录与同一审计位置的归档不一致")
        return old

    @staticmethod
    def name(state,raw):
        return "anchor-%020d-%s.json"%(state["count"],sha256(raw).hexdigest())

    def flush(self,db):
        try:
            old=self.check(db)
            state=anchor(db)
            if not state["count"]:
                self.healthy_at=time.monotonic()
                self.error=None
                return {"count":0}
            if old!=state:
                if old and old["count"]==state["count"]:
                    raise ValueError("业务表变化没有对应审计事件")
                raw=canonical(state)
                target=self.path/self.name(state,raw)
                # Write a complete private file before atomically publishing a new, non-overwriting link.
                tmp=self.path/(".checkpoint-"+os.urandom(12).hex())
                try:
                    with tmp.open("xb") as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.link(tmp,target)
                finally:
                    tmp.unlink(missing_ok=True)
            if old!=state or not db.execute("SELECT id FROM archive_receipt WHERE id=1").fetchone():
                db.execute("INSERT OR REPLACE INTO archive_receipt VALUES(1,?,?)",(state["count"],state["head"]))
            self.last=dict(count=state["count"],head=state["head"],at=store.utc())
            self.healthy_at=time.monotonic()
            self.error=None
            return self.last
        except Exception:
            self.error="归档未成功，请核实挂载、权限和事件链。系统会定期重试。"
            raise

    def start(self,dbpath):
        def loop():
            while not self.stop.is_set():
                try:
                    with closing(store.connect(dbpath)) as db:
                        db.execute("BEGIN IMMEDIATE")
                        self.flush(db)
                        db.commit()
                except Exception:
                    self.error="独立归档失败，已暂停业务写入。"
                    print("独立归档失败，请检查归档状态。",flush=True)
                self.stop.wait(self.interval)
        self.thread=threading.Thread(target=loop,daemon=True)
        self.thread.start()

    def close(self,dbpath):
        self.stop.set()
        self.thread.join()
        with closing(store.connect(dbpath)) as db:
            self.flush(db)

