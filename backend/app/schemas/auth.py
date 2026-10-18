"""认证与用户 DTO（规格 §11.1 / 设计 §3.4）。"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel


class LoginRequest(ApiModel):
    """登录请求。"""

    username: str = Field(min_length=1, max_length=64, description="登录名")
    password: str = Field(min_length=1, max_length=72, description="密码")


class RefreshRequest(ApiModel):
    """刷新请求。"""

    refresh_token: str = Field(min_length=1, description="refresh 令牌")


class LogoutRequest(ApiModel):
    """登出请求（吊销 refresh 令牌）。"""

    refresh_token: str = Field(min_length=1, description="待吊销的 refresh 令牌")


class TokenPair(BaseModel):
    """双令牌响应（access 短期 + refresh 长期）。"""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="access 令牌有效期（秒）")


class UserProjectBrief(BaseModel):
    """当前用户的项目成员身份。"""

    project_id: int
    role_code: str


class UserMe(BaseModel):
    """当前用户信息与角色（设计 §3.4）。"""

    id: int
    username: str
    display_name: str
    email: str | None
    global_roles: list[str]
    projects: list[UserProjectBrief]


class UserOut(BaseModel):
    """用户输出（管理端点）。"""

    id: int
    username: str
    display_name: str
    email: str | None
    status: int
    global_roles: list[str]
    created_at: datetime


class UserCreate(ApiModel):
    """创建用户（管理员）。"""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=72, description="初始密码（至少 8 位）")
    display_name: str = Field(min_length=1, max_length=64)
    email: str | None = Field(default=None, max_length=128)
    role_codes: list[str] = Field(min_length=1, description="全局角色 code 列表")


class UserRolesUpdate(ApiModel):
    """全局角色分配（整组替换）。"""

    role_codes: list[str] = Field(min_length=1, description="全局角色 code 列表（全量替换）")
