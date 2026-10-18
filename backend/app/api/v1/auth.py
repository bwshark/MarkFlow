"""认证与用户端点（规格 §11.1）。

- ``POST /auth/login`` / ``POST /auth/refresh`` 公开；
- ``POST /auth/logout`` / ``GET /users/me`` 需 JWT；
- 用户管理（列表/创建/角色分配）需全局 ADMIN。
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, DbSession, require_global_roles
from app.core.errors import ok_response
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenPair,
    UserCreate,
    UserMe,
    UserOut,
    UserRolesUpdate,
)
from app.schemas.common import ApiResponse, Page, PageParams
from app.services.auth_service import AuthService
from app.services.user_service import UserService

router = APIRouter(tags=["auth"])


@router.post("/auth/login", response_model=ApiResponse[TokenPair], summary="登录")
def login(dto: LoginRequest, db: DbSession) -> dict[str, object]:
    """登录并签发双令牌（access 30min + refresh 7d）。"""
    return ok_response(AuthService.login(dto, db))


@router.post("/auth/refresh", response_model=ApiResponse[TokenPair], summary="刷新令牌")
def refresh(dto: RefreshRequest, db: DbSession) -> dict[str, object]:
    """校验 refresh 令牌并签发新 access 令牌。"""
    return ok_response(AuthService.refresh(dto, db))


@router.post("/auth/logout", response_model=ApiResponse[None], summary="登出（吊销 refresh）")
def logout(dto: LogoutRequest, db: DbSession) -> dict[str, object]:
    """吊销 refresh 令牌（幂等）。"""
    AuthService.logout(dto, db)
    return ok_response(None)


@router.get("/users/me", response_model=ApiResponse[UserMe], summary="当前用户")
def me(user: CurrentUser, db: DbSession) -> dict[str, object]:
    """当前用户信息：全局角色 + 项目成员身份。"""
    return ok_response(AuthService.me(user, db))


@router.get(
    "/users",
    response_model=ApiResponse[Page[UserOut]],
    summary="用户列表（管理员）",
    dependencies=[Depends(require_global_roles("ADMIN"))],
)
def list_users(
    params: Annotated[PageParams, Depends()],
    db: DbSession,
) -> dict[str, object]:
    """分页用户列表（含全局角色）。"""
    return ok_response(UserService.list_users(params, db))


@router.post(
    "/users",
    response_model=ApiResponse[UserOut],
    summary="创建用户（管理员）",
    dependencies=[Depends(require_global_roles("ADMIN"))],
)
def create_user(dto: UserCreate, db: DbSession) -> dict[str, object]:
    """创建用户并分配全局角色。"""
    return ok_response(UserService.create_user(dto, db))


@router.put(
    "/users/{user_id}/roles",
    response_model=ApiResponse[UserOut],
    summary="分配角色（管理员）",
    dependencies=[Depends(require_global_roles("ADMIN"))],
)
def update_user_roles(
    user_id: int,
    dto: UserRolesUpdate,
    db: DbSession,
) -> dict[str, object]:
    """整组替换用户全局角色。"""
    return ok_response(UserService.update_roles(user_id, dto, db))
