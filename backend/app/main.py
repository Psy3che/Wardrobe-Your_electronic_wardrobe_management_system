"""FastAPI 应用入口：独立运行的 Web 服务器端服务（课题强制要求）。

运行：``uvicorn app.main:app --host 0.0.0.0 --port 8000``（在 backend/ 目录下）。
接口文档：/docs（Swagger UI）与 /redoc。
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import init_db
from .i18n import LocalizeMiddleware
from .pipeline import imagegen, llm_recognition, segmentation
from .pipeline.runner import runner
from .routers import account, auth, clothes, demo, jobs, meta, outfits, parse, stats, usage

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
log = logging.getLogger("wardrobe")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    runner.start()
    log.info("服务已启动，存储目录 %s", settings.storage_path)
    log.info("属性识别后端：%s", llm_recognition.status())
    log.info("商品图生成：%s", imagegen.status())
    backends = segmentation.available_backends()
    log.info("分割后端：%s", " → ".join(backends))
    if backends == ["grabcut"]:
        log.warning("未安装 rembg，分割只能用 GrabCut，衣物常被切掉一部分。请用 Python 3.13/3.14 环境安装 requirements.txt")
    yield
    runner.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="数字衣橱管理系统后端服务：鉴权、衣物档案、图像处理流水线（质量判定/分割/增强/识别）、穿搭与统计。",
    lifespan=lifespan,
)
app.add_middleware(LocalizeMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,  # 使用 Bearer 令牌而非 Cookie
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def access_log(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000
    logging.getLogger("wardrobe.http").info(
        "%s %s -> %s (%.0f ms)", request.method, request.url.path, response.status_code, ms
    )
    return response


for r in (meta.router, auth.router, clothes.router, jobs.router, outfits.router,
          usage.router, stats.router, account.router, demo.router, parse.router):
    app.include_router(r)
