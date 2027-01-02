"""Trust an OIDC gateway only after validating its signed, audience-bound JWT on every call."""
import json
from hashlib import sha256
from pathlib import Path
import re
from urllib.parse import urlsplit
from .core.worklist import unique
from .store import record, encoded

NAME = re.compile(r"[a-z][a-z0-9._-]{2,39}")
ROLES = ("admin","analyst","auditor","reviewer","arbiter")


def check(value):
    if not value:
        raise ValueError("身份配置或凭据不符合组织要求")


def config(path):
    return json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique)


class Gateway:
    def __init__(self, file):
        try:
            import jwt
            from cryptography.hazmat.primitives.serialization import load_pem_public_key
            from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
        except ImportError:
            raise ValueError("企业模式需要在隔离环境中安装 PyJWT[crypto]") from None
        self.jwt=jwt
        path=Path(file).resolve()
        self.path=path
        c=config(path)
        self.fixed={k:v for k,v in c.items() if k!="keys"}
        self.key_hashes={}
        self.origin=c["origin"]
        target=urlsplit(self.origin)
        check(target.scheme=="https" and target.hostname and not target.username and
              self.origin=="https://"+target.netloc)
        self.host=target.netloc
        self.issuer=c["issuer"]
        self.aud=c["audience"]
        check(urlsplit(self.issuer).scheme=="https" and urlsplit(self.issuer).hostname and bool(self.aud) and isinstance(self.aud,str))
        self.scope={k:c[k] for k in ("org","entity","system","timezone")}
        self.logout=c.get("logout","/sso/logout")
        check(re.fullmatch(r"/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*",self.logout))
        self.directory=path.parent/c["directory"]
        self.keys={}
        for kid,name in c["keys"].items():
            data=(path.parent/name).read_bytes()
            key=load_pem_public_key(data)
            self.key_hashes[kid]=sha256(data).hexdigest()
            check(isinstance(key,RSAPublicKey) and key.key_size>=2048 and kid)
            self.keys[kid]=key
        check(self.keys)
        self.principals=self.people()

    def people(self):
        data=config(self.directory)
        by_sub={}
        names=set()
        people=set()
        for u in data["people"]:
            n,p=u["name"],u["person"]
            check(NAME.fullmatch(n) and n not in names and isinstance(p,str) and
                  re.fullmatch("[a-z0-9._-]{1,80}",p) and p not in people)
            check(u["role"] in ROLES and type(u["enabled"]) is bool)
            check(isinstance(u["subjects"],list) and u["subjects"])
            names.add(n)
            people.add(p)
            for s in u["subjects"]:
                check(isinstance(s,str) and s.strip() and len(s)<=255 and s not in by_sub)
                by_sub[s]=u
        return data["people"],by_sub

    def authorize(self, db, assertion):
        # An atomic policy replacement permits overlap then retirement of public keys.
        # Never fall back to the old policy on I/O failure or changes to the trust boundary.
        policy=Gateway(self.path)
        check(self.fixed==policy.fixed)
        return policy.verify_and_sync(db,assertion)

    def verify_and_sync(self, db, assertion):
        check(isinstance(assertion,str) and 0<len(assertion)<12000)
        header=self.jwt.get_unverified_header(assertion)
        key=self.keys[header["kid"]]
        claims=self.jwt.decode(assertion,key,algorithms=["RS256"],issuer=self.issuer,
            audience=self.aud,options={"require":["iss","aud","sub","iat","exp","org","entity"],
                                       "strict_aud":True})
        check(0 < claims["exp"]-claims["iat"] <= 600)
        check(all(claims[k]==self.scope[k] for k in ("org","entity")))
        users,by_sub=self.principals
        principal=by_sub[claims["sub"]]
        check(principal["enabled"])
        digest=sha256(encoded(self.key_hashes).encode()).hexdigest()
        prior=db.execute("SELECT detail FROM events WHERE action='gateway_keys' ORDER BY seq DESC LIMIT 1").fetchone()
        if not prior or json.loads(prior[0]).get("digest")!=digest:
            record(db,"gateway","directory","gateway_keys",detail={"digest":digest,"count":len(self.keys)})
        # Historical bindings may be disabled or removed, never reissued to a different person.
        for row in db.execute("SELECT * FROM users WHERE enabled=1"):
            if not any(row["name"]==u["name"] and u["enabled"] for u in users):
                db.execute("UPDATE users SET enabled=0 WHERE name=?",(row["name"],))
                record(db,"gateway","directory","disable",row["name"])
        for u in users:
            name=u["name"]
            old=db.execute("SELECT * FROM users WHERE name=?",(name,)).fetchone()
            check(not old or old["person"]==u["person"])
            if not old or old["role"]!=u["role"] or old["enabled"]!=u["enabled"]:
                db.execute("""INSERT INTO users(name,person,role,pwd,enabled,change)
                              VALUES(?,?,?,'!',?,0) ON CONFLICT(name) DO UPDATE
                              SET role=excluded.role,enabled=excluded.enabled""",
                           (name,u["person"],u["role"],u["enabled"]))
                record(db,"gateway","directory","sync",name,detail=dict(role=u["role"],enabled=u["enabled"]))
            for sub in u["subjects"]:
                existing=db.execute("SELECT name FROM subjects WHERE subject=?",(sub,)).fetchone()
                check(not existing or existing[0]==name)
                if not existing:
                    db.execute("INSERT INTO subjects VALUES(?,?)",(sub,name))
                    record(db,"gateway","directory","bind",name)
        return principal["name"]
