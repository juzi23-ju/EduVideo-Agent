"""Local-only workbench boundaries and safe operational telemetry."""
import base64
import hmac
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse


def redact(value):
    text = str(value)
    for name in ("EDU_ACCESS_TOKEN","BAILIAN_API_KEY","DASHSCOPE_API_KEY","LLM_API_KEY"):
        secret = os.getenv(name)
        if secret:
            text = text.replace(secret, "[redacted]")
    text = re.sub(r"(?i)\b(?:Bearer|Basic)\s+\S+|sk-[\w-]{8,}", "[redacted]", text)
    text = re.sub(r"""(?i)(?:api[_-]?key|token|password|secret)["']?\s*[:=]\s*["']?[^"'\s,;&]+""",
                  "[redacted]", text)
    return text[:500]


def audit_logger(output):
    logger = logging.Logger("workbench")
    logger.addHandler(RotatingFileHandler(output/"operations.jsonl", maxBytes=2_000_000,
                                         backupCount=3, encoding="utf8", delay=True))
    return logger


class LocalGuard:
    def __init__(self, app, logger, token):
        self.app, self.logger = app, logger
        self.auth = b"Basic " + base64.b64encode(("edu:"+token).encode()) if token else None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope,receive,send)
        headers = Headers(scope=scope)
        request_id = uuid.uuid4().hex
        started = time.monotonic()
        status = 500
        sent = False
        async def respond(message):
            nonlocal status, sent
            if message["type"] == "http.response.start":
                status, sent = message["status"], True
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = request_id
                h["Cache-Control"] = "no-store"
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
            await send(message)

        async def reject(code, reason, extra=None):
            await JSONResponse({"detail":reason,"request_id":request_id},code,
                               headers=extra)(scope,receive,respond)

        try:
            peer = (scope.get("client") or ("",))[0]
            host = headers.get("host","").lower()
            local = peer in {"127.0.0.1","::1"} and re.fullmatch(
                r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?",host)
            if not local and not (peer=="testclient" and host=="testserver"):
                return await reject(403,"仅允许本机访问")
            if self.auth and not hmac.compare_digest(headers.get("authorization","").encode(),self.auth):
                return await reject(401,"需要工作台凭据",{"WWW-Authenticate":'Basic realm="EduVideo"'})
            if scope["method"] not in ("GET","HEAD"):
                origin = headers.get("origin")
                if ((origin and origin.lower()!=scope["scheme"]+"://"+host)
                        or headers.get("sec-fetch-site")=="cross-site"):
                    return await reject(403,"拒绝跨站请求")
                upload = scope["path"] in ("/api/studio/upload","/api/assets/image")
                limit = 250*1024**2 if upload else 2*1024**2
                size = headers.get("content-length","0")
                if not size.isascii() or not size.isdigit() or len(size)>12 or int(size)>limit:
                    return await reject(413,"请求体过大")
                if not upload:
                    body=bytearray()
                    while True:
                        msg=await receive()
                        if msg["type"]=="http.disconnect":
                            return
                        if len(body)+len(msg.get("body",b""))>limit:
                            return await reject(413,"请求体过大")
                        body.extend(msg.get("body",b""))
                        if not msg.get("more_body"):
                            break
                    consumed=False
                    async def replay():
                        nonlocal consumed
                        if consumed:
                            return await receive()
                        consumed=True
                        return {"type":"http.request","body":bytes(body),"more_body":False}
                    return await self.app(scope,replay,respond)
            await self.app(scope,receive,respond)
        except Exception as exc:
            if sent:
                raise
            self.logger.error(json.dumps(dict(id=request_id,error=type(exc).__name__)))
            await reject(500,"处理失败，请凭请求编号查看操作日志")
        finally:
            route=getattr(scope.get("route"),"path","unmatched")
            self.logger.info(json.dumps(dict(at=time.time(),id=request_id,method=scope["method"],
                                             route=route,status=status,ms=round((time.monotonic()-started)*1000))))
