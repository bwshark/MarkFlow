"""数据集快照端点（规格 §11.3 / §6.2 / T03）。

快照是导出/训练的可复现基线：创建时计算文件级 + 整体 SHA-256 指纹并落盘 manifest。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, DbSession, require_dataset_member, require_snapshot_member
from app.core.errors import ok_response
from app.models.dataset import Dataset
from app.models.snapshot import DatasetSnapshot
from app.schemas.common import ApiResponse
from app.schemas.snapshot import SnapshotCreateIn, SnapshotDetailOut, SnapshotOut
from app.services.snapshot_service import SnapshotService

router = APIRouter(tags=["snapshots"])


@router.post(
    "/datasets/{dataset_id}/snapshots",
    response_model=ApiResponse[SnapshotDetailOut],
    summary="创建数据集快照（指纹冻结）",
)
def create_snapshot(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    user: CurrentUser,
    db: DbSession,
    dto: SnapshotCreateIn | None = None,
) -> dict[str, object]:
    """创建不可变快照（版本自增），返回指纹与 manifest。"""
    note = dto.note if dto is not None else None
    return ok_response(SnapshotService.create(dataset, user.id, db, note))


@router.get(
    "/datasets/{dataset_id}/snapshots",
    response_model=ApiResponse[list[SnapshotOut]],
    summary="快照历史列表",
)
def list_snapshots(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    db: DbSession,
) -> dict[str, object]:
    """数据集快照历史（版本倒序）。"""
    return ok_response(SnapshotService.list_for_dataset(dataset.id, db))


@router.get(
    "/snapshots/{snapshot_id}",
    response_model=ApiResponse[SnapshotDetailOut],
    summary="快照详情（manifest / 指纹）",
)
def get_snapshot(
    snapshot: Annotated[DatasetSnapshot, Depends(require_snapshot_member())],
    db: DbSession,
) -> dict[str, object]:
    """快照详情：含文件级指纹清单与类别/统计。"""
    return ok_response(SnapshotService.detail(snapshot.id, db))
