"""MarkFlow FastAPI 入口。

职责（设计文档 §2.1）：创建 app、CORS、统一响应/异常中间件、挂载 ``/api/v1``
聚合路由、lifespan 生命周期占位（训练调度器与模型池空闲回收随 M3/T04 接线）。

启动：``uvicorn app.main:app --port 18117``（限定单进程，见设计 §1.2 进程模型约束）。
注意：本机 8000 被 DataAgent 后端占用，勿用；低位端口多被 Windows 保留，用 18117/18118。
"""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import (
    AppError,
    app_error_handler,
    http_error_handler,
    ok_response,
    unhandled_error_handler,
    validation_error_handler,
)
from app.core.logging import new_request_id, request_id_var, setup_logging

logger = logging.getLogger(__name__)
settings: Settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """应用生命周期：启动期配置日志；调度器/模型池回收随 M3、T04 接线。"""
    setup_logging("DEBUG" if settings.debug else "INFO")
    logger.info(
        "MarkFlow 启动 env=%s debug=%s",
        settings.environment,
        settings.debug,
    )
    yield
    logger.info("MarkFlow 关闭")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
    """请求上下文中间件：透传/生成 request id，输出访问日志。"""
    request_id_var.set(request.headers.get("x-request-id") or new_request_id())
    started = time.perf_counter()
    response: Response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["x-request-id"] = request_id_var.get()
    logger.info(
        "%s %s -> %s (%.1fms)",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


# 统一异常处理：业务错误 -> {code, data, message}；未捕获异常 -> 9001
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)
# 框架层错误统一入信封：参数校验 -> 9004（HTTP 400）；HTTP 异常 -> 9005（保持原状态）
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(StarletteHTTPException, http_error_handler)

# /api/v1 聚合路由挂载点（各模块路由在 api/v1/router.py 注册）
app.include_router(api_router)


@app.get("/health")
def health() -> dict[str, object]:
    """健康检查：返回统一响应包 ``{code, data, message}``。"""
    return ok_response(
        {
            "status": "up",
            "version": app.version,
            "environment": settings.environment,
        }
    )
