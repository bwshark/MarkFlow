"""类别字典端点（规格 §11.4）。

路径不带 project 上下文，成员关系按 body/资源反查项目后校验（非成员统一 403）。
"""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.core.deps import CurrentUser, DbSession, get_project_member_or_403
from app.core.errors import AppError, ErrorCode, ok_response
from app.models.dataset import Category
from app.schemas.category import CategoryCreate, CategoryOut, CategoryUpdate
from app.schemas.common import ApiResponse
from app.services.category_service import CategoryService

router = APIRouter(tags=["categories"])


def _load_category_or_404(category_id: int, db: DbSession) -> Category:
    """加载类别（不存在即 404）。"""
    category = db.get(Category, category_id)
    if category is None or category.deleted_at is not None:
        raise AppError(ErrorCode.CATEGORY_NOT_FOUND)
    return category


@router.get("/categories", response_model=ApiResponse[list[CategoryOut]], summary="类别字典")
def list_categories(
    project_id: Annotated[int, Query(description="项目 ID")],
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """项目类别列表（成员可见）。"""
    get_project_member_or_403(db, user, project_id)
    return ok_response(CategoryService.list_for_project(project_id, db))


@router.post("/categories", response_model=ApiResponse[CategoryOut], summary="新增类别")
def create_category(dto: CategoryCreate, user: CurrentUser, db: DbSession) -> dict[str, object]:
    """新增类别（需为该项目成员；同项目名称唯一）。"""
    get_project_member_or_403(db, user, dto.project_id)
    return ok_response(CategoryService.create(dto, db))


@router.put(
    "/categories/{category_id}",
    response_model=ApiResponse[CategoryOut],
    summary="重命名/合并/禁用类别",
)
def update_category(
    category_id: Annotated[int, Path(description="类别 ID")],
    dto: CategoryUpdate,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """重命名（触发 schema 迁移记录）/ 改色 / 启用禁用。"""
    category = _load_category_or_404(category_id, db)
    get_project_member_or_403(db, user, category.project_id)
    return ok_response(CategoryService.update(category_id, dto, user, db))


@router.delete(
    "/categories/{category_id}",
    response_model=ApiResponse[None],
    summary="删除类别",
)
def delete_category(
    category_id: Annotated[int, Path(description="类别 ID")],
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """逻辑删除类别。"""
    category = _load_category_or_404(category_id, db)
    get_project_member_or_403(db, user, category.project_id)
    CategoryService.delete(category_id, db)
    return ok_response(None)
