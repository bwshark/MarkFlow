"""通用 DTO：分页参数/响应与统一响应包基类（设计 §2.1 / §3.4）。

统一响应信封（规格 §11）：``{"code": 0, "data": ..., "message": "ok"}``；
``code=0`` 成功，业务错误为 4 位数字（``core/errors.py``）。
请求 DTO 一律 ``extra="forbid"``；时间输出 ISO 8601 UTC。
"""

from typing import TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiResponse[T](BaseModel):
    """统一响应包。"""

    code: int = 0
    data: T | None = None
    message: str = "ok"


class PageParams(BaseModel):
    """分页查询参数。"""

    page: int = Field(default=1, ge=1, description="页码（从 1 开始）")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数（上限 100）")


class Page[T](BaseModel):
    """分页响应体。"""

    items: list[T]
    total: int = Field(description="总条数")
    page: int = Field(description="当前页码")
    page_size: int = Field(description="每页条数")


class ApiModel(BaseModel):
    """请求 DTO 基类：禁止额外字段（设计 §3.4）。"""

    model_config = ConfigDict(extra="forbid")
