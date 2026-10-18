"""通用依赖：DB Session、当前用户、项目成员校验、角色守卫（设计 §2.1）。

角色模型（规格 §1.3 / F-P0-02）：
- 全局角色（``user_role``）：用户管理类系统操作（``require_global_roles``）；
- 项目内角色（``project_member.role_code``）：项目级操作，**优先级高于全局角色**
  （规格 §10.2 注释）；项目端点一律先校验成员关系，非成员统一 403 不泄露存在性；
- 项目创建者自动成为成员且角色为 ADMIN，因此成员关系覆盖 owner 情形。
"""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode
from app.core.security import TOKEN_TYPE_ACCESS, decode_token, token_user_id
from app.models.dataset import Dataset, Image
from app.models.project import ProjectMember
from app.models.snapshot import DatasetSnapshot
from app.models.user import User

_settings = get_settings()

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _get_engine() -> tuple[Engine, sessionmaker[Session]]:
    """惰性创建引擎（避免 import 期连库，方便测试与环境切换）。"""
    global _engine, _SessionLocal
    if _engine is None or _SessionLocal is None:
        _engine = create_engine(
            _settings.database_url,
            pool_pre_ping=True,
            future=True,
        )
        _SessionLocal = sessionmaker(
            bind=_engine,
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )
    return _engine, _SessionLocal


def get_db() -> Iterator[Session]:
    """请求级 DB Session（关闭即回滚未提交事务；事务边界在各 service 方法内）。"""
    _, session_local = _get_engine()
    db = session_local()
    try:
        yield db
    finally:
        db.close()


DbSession = Annotated[Session, Depends(get_db)]

_bearer = HTTPBearer(auto_error=False, description="JWT Bearer Token")


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> User:
    """解析 Bearer 令牌并返回当前启用用户。"""
    if credentials is None or not credentials.credentials:
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "缺少认证令牌")
    payload = decode_token(credentials.credentials, TOKEN_TYPE_ACCESS)
    user = db.get(User, token_user_id(payload))
    if user is None or user.deleted_at is not None:
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "用户不存在或登录状态失效")
    if user.status != 1:
        raise AppError(ErrorCode.PERMISSION_DENIED, "账号已禁用")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_global_roles(*role_codes: str) -> Callable[[User], User]:
    """全局角色守卫工厂（用户管理类端点，规格 §11.1）。"""

    async def dependency(user: CurrentUser) -> User:
        if not set(role_codes) & set(user.role_codes):
            raise AppError(
                ErrorCode.PERMISSION_DENIED,
                f"该操作需要全局角色：{' / '.join(role_codes)}",
            )
        return user

    return dependency


def get_project_member_or_403(db: Session, user: User, project_id: int) -> ProjectMember:
    """项目成员校验：非成员（含项目不存在）统一 403，不泄露存在性。"""
    member = db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user.id,
        )
    ).scalar_one_or_none()
    if member is None:
        raise AppError(ErrorCode.NOT_PROJECT_MEMBER)
    return member


def require_project_member(path_param: str = "project_id") -> Callable[..., ProjectMember]:
    """项目成员守卫工厂：校验路径参数中的项目成员关系。"""

    async def dependency(
        project_id: Annotated[int, Path(alias=path_param, description="项目 ID")],
        db: DbSession,
        user: CurrentUser,
    ) -> ProjectMember:
        return get_project_member_or_403(db, user, project_id)

    return dependency


def require_project_roles(
    *role_codes: str, path_param: str = "project_id"
) -> Callable[[ProjectMember], ProjectMember]:
    """项目内角色守卫工厂（如项目 ADMIN 才能编辑/成员管理/归档）。"""
    member_dependency = require_project_member(path_param)

    async def dependency(
        member: Annotated[ProjectMember, Depends(member_dependency)],
    ) -> ProjectMember:
        if member.role_code not in role_codes:
            raise AppError(
                ErrorCode.PERMISSION_DENIED,
                f"该操作需要项目角色：{' / '.join(role_codes)}",
            )
        return member

    return dependency


def require_dataset_member() -> Callable[..., Dataset]:
    """数据集成员守卫：按 dataset_id 反查项目并校验成员关系。"""
    async def dependency(
        dataset_id: Annotated[int, Path(description="数据集 ID")],
        db: DbSession,
        user: CurrentUser,
    ) -> Dataset:
        dataset = db.get(Dataset, dataset_id)
        if dataset is None or dataset.deleted_at is not None:
            raise AppError(ErrorCode.DATASET_NOT_FOUND)
        get_project_member_or_403(db, user, dataset.project_id)
        return dataset

    return dependency


def require_image_member() -> Callable[..., Image]:
    """图片成员守卫：按 image_id 反查数据集与项目并校验成员关系。"""
    async def dependency(
        image_id: Annotated[int, Path(description="图片 ID")],
        db: DbSession,
        user: CurrentUser,
    ) -> Image:
        image = db.get(Image, image_id)
        if image is None or image.deleted_at is not None:
            raise AppError(ErrorCode.IMAGE_NOT_FOUND)
        dataset = db.get(Dataset, image.dataset_id)
        if dataset is None or dataset.deleted_at is not None:
            raise AppError(ErrorCode.DATASET_NOT_FOUND)
        get_project_member_or_403(db, user, dataset.project_id)
        return image

    return dependency


def require_snapshot_member() -> Callable[..., DatasetSnapshot]:
    """快照成员守卫：按 snapshot_id 反查数据集所属项目并校验成员关系。"""
    async def dependency(
        snapshot_id: Annotated[int, Path(description="快照 ID")],
        db: DbSession,
        user: CurrentUser,
    ) -> DatasetSnapshot:
        snapshot = db.get(DatasetSnapshot, snapshot_id)
        if snapshot is None:
            raise AppError(ErrorCode.SNAPSHOT_NOT_FOUND)
        dataset = db.get(Dataset, snapshot.dataset_id)
        if dataset is None or dataset.deleted_at is not None:
            raise AppError(ErrorCode.DATASET_NOT_FOUND)
        get_project_member_or_403(db, user, dataset.project_id)
        return snapshot

    return dependency


__all__ = [
    "CurrentUser",
    "DbSession",
    "get_current_user",
    "get_db",
    "get_project_member_or_403",
    "require_dataset_member",
    "require_global_roles",
    "require_image_member",
    "require_project_member",
    "require_project_roles",
    "require_snapshot_member",
]
