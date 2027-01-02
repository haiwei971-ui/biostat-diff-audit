"""Loopback-only HTTP transport for a single local workstation."""
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import re
import socket
import threading
from .service import Error
from .core.worklist import unique, canonical

STATIC={"/": ("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/app.css":("app.css","text/css")}
MAX_BODY = 33_000_000


class Local(ThreadingHTTPServer):
    daemon_threads=False
    def __init__(self,app,port):
        self.app=app
        self.limit=threading.BoundedSemaphore(6)
        super().__init__(("127.0.0.1",port),Handler)
        self.host=f"127.0.0.1:{self.server_port}"
        self.origin="http://"+self.host
        if app.identity:
            self.host=app.identity.host
            self.origin=app.identity.origin
        self.cookie="harvey_"+str(self.server_port)

    def get_request(self):
        client,addr=super().get_request()
        client.settimeout(15)
        return client,addr

    def process_request(self, request, client_address):
        self.limit.acquire()
        try:
            super().process_request(request, client_address)
        except Exception:
            self.limit.release()
            raise

    def process_request_thread(self,*args):
        try:
            super().process_request_thread(*args)
        finally:
            self.limit.release()


class Handler(BaseHTTPRequestHandler):
    server_version="Harvey"
    sys_version=""
    def log_message(self,*args):
        pass  # Never log incoming URLs or form values.

    def send_data(self,status,data,ctype="application/json",cookie=None,download=None):
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        if cookie is not None:
            self.send_header("Set-Cookie",f"{self.server.cookie}={cookie}; Path=/api/; HttpOnly; SameSite=Strict"
                             + ("" if cookie else "; Max-Age=0"))
        if download:
            self.send_header("Content-Disposition",f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path not in STATIC or self.headers.get_all("Host")!=[self.server.host]:
            return self.send_data(404,b"{}")
        name,mime=STATIC[self.path]
        raw=files("harvey_console").joinpath("static").joinpath(name).read_bytes()
        self.send_data(200,raw,mime+"; charset=utf-8")

    def reject(self,status):
        self.server.app.rejected()
        self.send_data(status,canonical({"error":"请求格式或来源不正确，请从程序打开的本地地址访问"}))

    def do_POST(self):
        h=self.headers
        if (h.get_all("Host")!=[self.server.host] or h.get_all("Origin")!=[self.server.origin]
                or h.get_all("X-Harvey")!=["1"] or h.get_content_type()!="application/json"
                or not re.fullmatch("/api/[a-z]+",self.path) or "Transfer-Encoding" in h
                or len(h.get_all("Content-Length",[]))!=1):
            return self.reject(403)
        try:
            length=int(h["Content-Length"])
            if not 0 < length <= MAX_BODY:
                return self.reject(413)
            op=self.path[5:]
            if op not in ("import","inspect","check") and length>16384:
                return self.reject(413)
            args=json.loads(self.rfile.read(length).decode("utf-8"),object_pairs_hook=unique)
            jar=SimpleCookie()
            jar.load(h.get("Cookie",""))
            morsel=jar.get(self.server.cookie)
        except (ValueError,CookieError,RecursionError,socket.timeout):
            return self.reject(400)
        try:
            assertions=h.get_all("X-Harvey-Identity",[])
            assertion=assertions[0] if len(assertions)==1 else None
            result,cookie=self.server.app.run(op,args,morsel.value if morsel else "",
                                              h.get("X-Actor","-"),assertion=assertion)
            if isinstance(result,tuple):
                filename,data=result
                return self.send_data(200,data,"application/octet-stream",download=filename)
            self.send_data(200,canonical(result),cookie=cookie)
        except Error as exc:
            self.send_data(exc.status,canonical({"error":str(exc)}))
        except Exception:
            self.send_data(500,canonical({"error":"本地存储异常，请检查空间和文件权限"}))
