"""One local SQLite file. Mutations and audit evidence commit together."""
import hashlib
import secrets
import sqlite3
from datetime import datetime, timezone

from .core.worklist import canonical
from .importer import digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 name TEXT PRIMARY KEY, role TEXT NOT NULL, pwd TEXT NOT NULL, person TEXT UNIQUE,
 enabled INTEGER NOT NULL, change INTEGER NOT NULL, fails INTEGER DEFAULT 0, locked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY, name TEXT REFERENCES users(name), created INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS batches(
 id INTEGER PRIMARY KEY, pin TEXT UNIQUE, label TEXT, creator TEXT REFERENCES users(name),
 created TEXT, report TEXT);
CREATE TABLE IF NOT EXISTS pairs(
 batch INTEGER PRIMARY KEY REFERENCES batches(id), a TEXT REFERENCES users(name),
 b TEXT REFERENCES users(name), CHECK(a<>b));
CREATE TABLE IF NOT EXISTS votes(
 batch INTEGER REFERENCES batches(id), task TEXT, name TEXT REFERENCES users(name),
 entry TEXT, created TEXT, PRIMARY KEY(batch,task,name));
CREATE TABLE IF NOT EXISTS actions(
 batch INTEGER REFERENCES batches(id), alert TEXT, name TEXT REFERENCES users(name),
 note TEXT, created TEXT, PRIMARY KEY(batch,alert));
CREATE TABLE IF NOT EXISTS templates(
 id INTEGER PRIMARY KEY, label TEXT, revision INTEGER, config TEXT, UNIQUE(label,revision));
CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY CHECK(id=1), key BLOB, scope TEXT);
CREATE TABLE IF NOT EXISTS archive_receipt(id INTEGER PRIMARY KEY CHECK(id=1),count INTEGER,head TEXT);
CREATE TABLE IF NOT EXISTS subjects(subject TEXT PRIMARY KEY, name TEXT REFERENCES users(name));
CREATE TABLE IF NOT EXISTS registry(
 batch INTEGER PRIMARY KEY REFERENCES batches(id), parent INTEGER UNIQUE REFERENCES batches(id),
 reason TEXT, kind TEXT, business TEXT, dataset TEXT, context TEXT, changes TEXT);
CREATE TABLE IF NOT EXISTS documents(
 batch INTEGER REFERENCES batches(id), doc TEXT, content TEXT, kind TEXT,
 PRIMARY KEY(batch,doc));
CREATE INDEX IF NOT EXISTS doc_key ON documents(doc);
CREATE TABLE IF NOT EXISTS vendors(
 batch INTEGER REFERENCES batches(id), local TEXT, source TEXT, stable TEXT, namespace TEXT,
 PRIMARY KEY(batch,local));
CREATE TABLE IF NOT EXISTS aliases(
 id INTEGER PRIMARY KEY, namespace TEXT, source TEXT, stable TEXT, effective TEXT,
 actor TEXT, at TEXT, reason TEXT, evidence TEXT, UNIQUE(namespace,source,effective));
CREATE TABLE IF NOT EXISTS signoffs(
 batch INTEGER PRIMARY KEY, actor TEXT, at TEXT, method TEXT, reference TEXT, comment TEXT);
CREATE TABLE IF NOT EXISTS assignments(
 id INTEGER PRIMARY KEY, batch INTEGER, a TEXT, b TEXT, actor TEXT, at TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS amendments(
 id INTEGER PRIMARY KEY, batch INTEGER, task TEXT, name TEXT, kind TEXT, entry TEXT,
 reason TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS locked(
 batch INTEGER, task TEXT, a TEXT, b TEXT, PRIMARY KEY(batch,task));
CREATE TABLE IF NOT EXISTS decisions(
 batch INTEGER, task TEXT, actor TEXT, entry TEXT, at TEXT, PRIMARY KEY(batch,task));
CREATE TABLE IF NOT EXISTS tickets(
 id INTEGER PRIMARY KEY, batch INTEGER, alert TEXT, actor TEXT, owner TEXT, due TEXT,
 status TEXT, note TEXT, evidence TEXT, at TEXT);
CREATE INDEX IF NOT EXISTS ticket_batch ON tickets(batch,alert);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, time TEXT, actor TEXT, role TEXT, action TEXT, target TEXT,
 result TEXT, detail TEXT, prev TEXT NOT NULL, hash TEXT NOT NULL);
"""
GENESIS = "0"*64


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def connect(path):
    con = sqlite3.connect(path, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA trusted_schema=OFF")
    return con


IMMUTABLE = ("workspace","subjects","registry","documents","vendors","aliases","signoffs",
             "assignments","amendments","locked","decisions","tickets","batches","votes","actions","templates","events")


def init(path, binding):
    with connect(path) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace'").fetchone():
                raise ValueError("请使用 v0.5 独立目录，旧库保留在 v0.4 回放")
            current = db.execute("SELECT scope FROM workspace WHERE id=1").fetchone()
            if not current or current[0]!=encoded(binding):
                raise ValueError("数据库绑定的法人、组织、来源或身份模式不匹配")
        db.executescript(SCHEMA)
        db.execute("INSERT OR IGNORE INTO workspace VALUES(1,?,?)",(secrets.token_bytes(32),encoded(binding)))
        for table in IMMUTABLE:
            for op in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS protect_{table}_{op} BEFORE {op} ON {table}
                               BEGIN SELECT RAISE(ABORT,'immutable'); END""")
        verify(db)
    db.close()


def encoded(obj):
    return canonical(obj).decode()


def record(db, actor, role, action, target="", result="ok", detail=None):
    prev = db.execute("SELECT seq,hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
    event = dict(seq=prev[0]+1 if prev else 1, time=utc(), actor=actor, role=role, action=action,
                 target=str(target), result=result, detail=encoded(detail or {}), prev=prev[1] if prev else GENESIS)
    event["hash"] = digest(canonical(event))
    db.execute("INSERT INTO events VALUES(:seq,:time,:actor,:role,:action,:target,:result,:detail,:prev,:hash)", event)
    return event


def validate(rows):
    last, n = GENESIS, 0
    for n, row in enumerate(rows, 1):
        entry = dict(row)
        current = entry.pop("hash")
        if entry["seq"] != n or last != entry["prev"] or current != digest(canonical(entry)):
            raise ValueError(f"审计链校验失败，事件 {n}")
        last = current
    return dict(count=n, head=last)


def verify(db):
    result = validate(db.execute("SELECT * FROM events ORDER BY seq"))
    if result["count"] == 0 and db.execute("SELECT 1 FROM users").fetchone():
        raise ValueError("审计日志缺失")
    for row in db.execute("SELECT pin,report FROM batches"):
        if digest(row["report"].encode())!=row["pin"]:
            raise ValueError("批次摘要校验失败")
    if db.execute("""SELECT 1 FROM (SELECT DISTINCT batch FROM assignments EXCEPT SELECT batch FROM pairs)
                  LIMIT 1""").fetchone():
        raise ValueError("当前复核分配缺失")
    if db.execute("""SELECT 1 FROM batches b LEFT JOIN registry r ON b.id=r.batch
                     WHERE r.batch IS NULL LIMIT 1""").fetchone():
        raise ValueError("批次登记缺失")
    for row in db.execute("SELECT * FROM pairs"):
        assignment=db.execute("SELECT a,b FROM assignments WHERE batch=? ORDER BY id DESC LIMIT 1",
                              (row["batch"],)).fetchone()
        if not assignment or tuple(assignment)!=(row["a"],row["b"]):
            raise ValueError("分配记录不一致")
    return result


def password(value, stored=None):
    salt = bytes.fromhex(stored.split("$")[0]) if stored else secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 600000)
    return salt.hex()+"$"+hashed.hex()


def matches(value, stored):
    return secrets.compare_digest(password(value, stored), stored)
