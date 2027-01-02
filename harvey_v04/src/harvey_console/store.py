"""One local SQLite file. Mutations and audit evidence commit together."""
import hashlib
import secrets
import sqlite3
from datetime import datetime, timezone

from .core.worklist import canonical
from .importer import digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 name TEXT PRIMARY KEY, role TEXT NOT NULL, pwd TEXT NOT NULL,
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


def init(path):
    with connect(path) as db:
        db.executescript(SCHEMA)
        for table in ("batches","votes","actions","templates","events"):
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
    return result


def password(value, stored=None):
    salt = bytes.fromhex(stored.split("$")[0]) if stored else secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 600000)
    return salt.hex()+"$"+hashed.hex()


def matches(value, stored):
    return secrets.compare_digest(password(value, stored), stored)
