"""标注与审核端点（规格 §11.4 / F-P0-05 / F-P0-11 / F-P0-14）。

覆盖画布读写、NMS、提交/审核、版本 diff、待审核队列与血缘查询。
图片级端点按 image_id 反查数据集与项目并校验成员关系。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.core.deps import CurrentUser, DbSession, require_image_member, require_project_member
from app.core.errors import ok_response
from app.models.dataset import Image
from app.schemas.annotation import (
    AnnotationBundleOut,
    AnnotationSaveIn,
    DiffOut,
    ImageStatusOut,
    NmsIn,
    NmsOut,
    ProvenanceOut,
    ReviewIn,
    ReviewQueueItem,
)
from app.schemas.common import ApiResponse, Page, PageParams
from app.services.annotation_service import AnnotationService

router = APIRouter(tags=["annotations"])


@router.get(
    "/images/{image_id}/annotations",
    response_model=ApiResponse[AnnotationBundleOut],
    summary="读取单图标注（含留痕历史）",
)
def get_annotations(
    image: Annotated[Image, Depends(require_image_member())],
    db: DbSession,
) -> dict[str, object]:
    """画布一次性加载：图片元信息 + 当前标注 + 历史版本。"""
    return ok_response(AnnotationService.bundle(image, db))


@router.put(
    "/images/{image_id}/annotations",
    response_model=ApiResponse[AnnotationBundleOut],
    summary="保存人工修正标注（写 diff 留痕）",
)
def save_annotations(
    image: Annotated[Image, Depends(require_image_member())],
    dto: AnnotationSaveIn,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """全量替换语义：按 id 增删改，版本 +1 并记录 added/removed/modified。"""
    return ok_response(AnnotationService.save(image, dto, user, db))


@router.post(
    "/images/{image_id}/nms",
    response_model=ApiResponse[NmsOut],
    summary="对当前框执行 NMS 过滤",
)
def run_nms(
    image: Annotated[Image, Depends(require_image_member())],
    dto: NmsIn,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """按 IoU 阈值抑制重叠低分框（默认同类间抑制）。"""
    return ok_response(AnnotationService.nms(image, dto, user, db))


@router.post(
    "/images/{image_id}/submit",
    response_model=ApiResponse[ImageStatusOut],
    summary="提交审核（标注员）",
)
def submit_image(
    image: Annotated[Image, Depends(require_image_member())],
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """提交后进入待审核队列，状态置 pending_review。"""
    return ok_response(AnnotationService.submit(image, user, db))


@router.post(
    "/images/{image_id}/review",
    response_model=ApiResponse[ImageStatusOut],
    summary="审核通过/驳回（审核员）",
)
def review_image(
    image: Annotated[Image, Depends(require_image_member())],
    dto: ReviewIn,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """通过 → approved；驳回 → rejected（必须附原因）。"""
    return ok_response(AnnotationService.review(image, dto, user, db))


@router.get(
    "/images/{image_id}/diff",
    response_model=ApiResponse[DiffOut],
    summary="前后版本标注 diff",
)
def annotation_diff(
    image: Annotated[Image, Depends(require_image_member())],
    db: DbSession,
    from_v: Annotated[int | None, Query(ge=0, description="起始版本（缺省取上一版）")] = None,
    to_v: Annotated[int | None, Query(ge=0, description="目标版本（缺省取最近一次变更）")] = None,
) -> dict[str, object]:
    """返回该版本区间的新增/删除/修改明细。"""
    return ok_response(AnnotationService.diff(image.id, from_v, to_v, db))


@router.get(
    "/projects/{project_id}/review/queue",
    response_model=ApiResponse[Page[ReviewQueueItem]],
    summary="待审核队列",
    dependencies=[Depends(require_project_member("project_id"))],
)
def review_queue(
    project_id: Annotated[int, Path(description="项目 ID")],
    params: Annotated[PageParams, Depends()],
    db: DbSession,
) -> dict[str, object]:
    """项目内 pending_review 图片，先进先审。"""
    return ok_response(AnnotationService.review_queue(project_id, params, db))


@router.get(
    "/images/{image_id}/provenance",
    response_model=ApiResponse[ProvenanceOut],
    summary="图片/标签血缘查询",
)
def image_provenance(
    image: Annotated[Image, Depends(require_image_member())],
    db: DbSession,
) -> dict[str, object]:
    """图片级 + 标签级血缘聚合（来源/置信度/噪声状态）。"""
    return ok_response(AnnotationService.provenance(image.id, db))
