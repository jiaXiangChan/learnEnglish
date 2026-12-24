"""study 后端入口。

只做三件事：认证（BFF 转发 auth-service + 本地验签）、块级进度、艾宾浩斯复习排期。
静态文件仍由 Caddy 提供，这里不碰页面。
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from . import db
from .auth import AuthMiddleware
from .routes import auth, progress, reviews

VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_pool()
    print(f"\n  study-server {VERSION} 启动（前缀 /api，由 Caddy 剥 /learn 后转发）\n", flush=True)
    yield
    await db.close_pool()


app = FastAPI(title="study-server", version=VERSION, lifespan=lifespan)
app.add_middleware(AuthMiddleware)

app.include_router(auth.router, prefix="/api")
app.include_router(progress.router, prefix="/api")
app.include_router(reviews.router, prefix="/api")


@app.get("/api/healthz", include_in_schema=False)
async def healthz():
    ok = await db.healthcheck()
    return JSONResponse({"ok": ok}, status_code=200 if ok else 503)
