"""数据集端点（规格 §11.3，T02 仅 CRUD + stats）。

上传/导入/导出/快照端点随 T03 补齐。数据集级端点按 dataset_id 反查项目并校验成员关系。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.deps import DbSession, require_dataset_member, require_project_member
from app.core.errors import ok_response
from app.schemas.common import ApiResponse, Page, PageParams
from app.schemas.dataset import (
    DatasetCreate,
    DatasetOut,
    DatasetStats,
    DatasetUpdate,
)
from app.services.dataset_service import DatasetService

router = APIRouter(tags=["datasets"])


@router.post(
    "/projects/{project_id}/datasets",
    response_model=ApiResponse[DatasetOut],
    summary="创建数据集",
    dependencies=[Depends(require_project_member("project_id"))],
)
def create_dataset(
    project_id: Annotated[int, Path(description="项目 ID")],
    dto: DatasetCreate,
    db: DbSession,
) -> dict[str, object]:
    """创建数据集（任何项目角色均可）。"""
    return ok_response(DatasetService.create(project_id, dto, db))


@router.get(
    "/projects/{project_id}/datasets",
    response_model=ApiResponse[Page[DatasetOut]],
    summary="数据集列表",
    dependencies=[Depends(require_project_member("project_id"))],
)
def list_datasets(
    project_id: Annotated[int, Path(description="项目 ID")],
    params: Annotated[PageParams, Depends()],
    db: DbSession,
) -> dict[str, object]:
    """项目下数据集列表（含统计）。"""
    return ok_response(DatasetService.list_for_project(project_id, params, db))


@router.get(
    "/datasets/{dataset_id}",
    response_model=ApiResponse[DatasetOut],
    summary="数据集详情",
    dependencies=[Depends(require_dataset_member())],
)
def get_dataset(
    dataset_id: Annotated[int, Path(description="数据集 ID")],
    db: DbSession,
) -> dict[str, object]:
    """数据集详情（含统计）。"""
    return ok_response(DatasetService.detail(dataset_id, db))


@router.put(
    "/datasets/{dataset_id}",
    response_model=ApiResponse[DatasetOut],
    summary="编辑数据集",
    dependencies=[Depends(require_dataset_member())],
)
def update_dataset(
    dataset_id: Annotated[int, Path(description="数据集 ID")],
    dto: DatasetUpdate,
    db: DbSession,
) -> dict[str, object]:
    """编辑数据集（名称 / 划分比例 / 状态）。"""
    return ok_response(DatasetService.update(dataset_id, dto, db))


@router.delete(
    "/datasets/{dataset_id}",
    response_model=ApiResponse[None],
    summary="删除数据集",
    dependencies=[Depends(require_dataset_member())],
)
def delete_dataset(
    dataset_id: Annotated[int, Path(description="数据集 ID")],
    db: DbSession,
) -> dict[str, object]:
    """逻辑删除数据集。"""
    DatasetService.delete(dataset_id, db)
    return ok_response(None)


@router.get(
    "/datasets/{dataset_id}/stats",
    response_model=ApiResponse[DatasetStats],
    summary="数据集统计",
    dependencies=[Depends(require_dataset_member())],
)
def dataset_stats(
    dataset_id: Annotated[int, Path(description="数据集 ID")],
    db: DbSession,
) -> dict[str, object]:
    """数据集统计（类别分布 / 空标注样本）。"""
    return ok_response(DatasetService.compute_stats(dataset_id, db))
