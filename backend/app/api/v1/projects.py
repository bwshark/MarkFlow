"""项目与成员端点（规格 §11.2）。

- 项目级资源一律先校验成员关系（非成员统一 403，不泄露存在性）；
- 编辑/成员管理/归档需项目内 ADMIN 角色；
- ``task_type`` 创建后不可改（F-P0-01），更新携带即返回 2002。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.deps import (
    CurrentUser,
    DbSession,
    require_project_member,
    require_project_roles,
)
from app.core.errors import ok_response
from app.schemas.common import ApiResponse, Page, PageParams
from app.schemas.project import MemberAdd, MemberOut, ProjectCreate, ProjectOut, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(tags=["projects"])


@router.post("/projects", response_model=ApiResponse[ProjectOut], summary="创建项目")
def create_project(dto: ProjectCreate, user: CurrentUser, db: DbSession) -> dict[str, object]:
    """创建项目（锁定 task_type；创建者自动成为 ADMIN 成员）。"""
    return ok_response(ProjectService.create(user, dto, db))


@router.get("/projects", response_model=ApiResponse[Page[ProjectOut]], summary="我的项目列表")
def list_projects(
    params: Annotated[PageParams, Depends()],
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """我的项目列表（owner 或成员，含我的角色）。"""
    return ok_response(ProjectService.list_for_user(user, params, db))


@router.get(
    "/projects/{project_id}",
    response_model=ApiResponse[ProjectOut],
    summary="项目详情",
    dependencies=[Depends(require_project_member("project_id"))],
)
def get_project(
    project_id: Annotated[int, Path(description="项目 ID")],
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """项目详情（成员可见）。"""
    return ok_response(ProjectService.get_checked(project_id, user, db))


@router.put(
    "/projects/{project_id}",
    response_model=ApiResponse[ProjectOut],
    summary="编辑项目",
    dependencies=[Depends(require_project_roles("ADMIN", path_param="project_id"))],
)
def update_project(
    project_id: Annotated[int, Path(description="项目 ID")],
    dto: ProjectUpdate,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """编辑项目（task_type 携带即 2002 拒绝）。"""
    return ok_response(ProjectService.update(user, project_id, dto, db))


@router.post(
    "/projects/{project_id}/members",
    response_model=ApiResponse[MemberOut],
    summary="添加成员",
    dependencies=[Depends(require_project_roles("ADMIN", path_param="project_id"))],
)
def add_member(
    project_id: Annotated[int, Path(description="项目 ID")],
    dto: MemberAdd,
    db: DbSession,
) -> dict[str, object]:
    """添加成员并设项目内角色。"""
    return ok_response(ProjectService.add_member(project_id, dto, db))


@router.delete(
    "/projects/{project_id}/members/{user_id}",
    response_model=ApiResponse[None],
    summary="移除成员",
    dependencies=[Depends(require_project_roles("ADMIN", path_param="project_id"))],
)
def remove_member(
    project_id: Annotated[int, Path(description="项目 ID")],
    user_id: Annotated[int, Path(description="待移除用户 ID")],
    db: DbSession,
) -> dict[str, object]:
    """移除成员（不允许移除创建者）。"""
    ProjectService.remove_member(project_id, user_id, db)
    return ok_response(None)


@router.post(
    "/projects/{project_id}/archive",
    response_model=ApiResponse[ProjectOut],
    summary="归档项目",
    dependencies=[Depends(require_project_roles("ADMIN", path_param="project_id"))],
)
def archive_project(
    project_id: Annotated[int, Path(description="项目 ID")],
    db: DbSession,
) -> dict[str, object]:
    """归档项目（status=2）。"""
    return ok_response(ProjectService.archive(project_id, db))
