"""日志配置：统一格式 + 级别 + request id 透传。

约定：所有应用模块使用 ``logging.getLogger(__name__)``（自动归属 ``app.*``
命名空间，由 ``setup_logging`` 统一挂 handler）；uvicorn 日志保持默认不动。
"""

import logging
import sys
import uuid
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_LOG_FORMAT = "%(asctime)s %(levelname)-8s [%(request_id)s] %(name)s: %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def new_request_id() -> str:
    """生成新的 request id（16 位十六进制）。"""
    return uuid.uuid4().hex[:16]


class _RequestIdFilter(logging.Filter):
    """将当前请求 id 注入日志记录。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def setup_logging(level: str = "INFO") -> None:
    """配置应用日志（幂等，可重复调用）。

    Args:
        level: 日志级别，如 ``"INFO"`` / ``"DEBUG"``。
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, _DATE_FORMAT))
    handler.addFilter(_RequestIdFilter())

    app_logger = logging.getLogger("app")
    app_logger.handlers.clear()
    app_logger.addHandler(handler)
    app_logger.setLevel(level.upper())
    app_logger.propagate = False
