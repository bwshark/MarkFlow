"""标注读写、留痕与审核流转（规格 F-P0-05 / F-P0-11 / F-P0-14 / §11.4）。

设计要点：
- **全量替换**：画布保存一次提交图片当前全部标注，服务端按 id 做 added/removed/modified diff；
- **留痕不可变**：每次内容变更版本 +1，并写 ``annotation_history``（submit/review_pass/
  review_reject/modify），diff_json 记录前后差异；
- **状态机**：unannotated → pending_review →（approved / rejected）；approved/rejected 被再次
  修改时回落到 unannotated，强制重新提交审核（避免"改完仍算通过"）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.engine.nms import nms_indices
from app.models.annotation import Annotation, AnnotationHistory
from app.models.dataset import Category, Dataset, Image
from app.models.user import User
from app.schemas.annotation import (
    AnnotationBundleOut,
    AnnotationOut,
    AnnotationProvenanceItem,
    AnnotationSaveIn,
    DiffOut,
    HistoryOut,
    ImageMetaOut,
    ImageStatusOut,
    NmsIn,
    NmsOut,
    ProvenanceOut,
    ReviewIn,
    ReviewQueueItem,
)
from app.schemas.common import Page, PageParams

# 已被人工改动后需要重新审核的状态
_RESET_ON_EDIT = ("approved", "rejected")


def _empty_diff() -> dict[str, list[Any]]:
    """空 diff 骨架（submit / review 无内容变更时使用）。"""
    return {"added": [], "removed": [], "modified": []}


def _snapshot(row: Annotation) -> dict[str, Any]:
    """标注内容快照（diff 用）。"""
    return {
        "id": row.id,
        "category_id": row.category_id,
        "shape_type": row.shape_type,
        "geometry": row.geometry_json,
        "hidden": bool(row.hidden),
        "confidence": row.confidence,
        "source": row.source,
    }


class AnnotationService:
    """标注领域服务。"""

    # ------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------

    @staticmethod
    def bundle(image: Image, db: Session) -> AnnotationBundleOut:
        """单图标注包：图片元信息 + 当前标注 + 留痕历史。"""
        rows = AnnotationService._rows(image.id, db)
        history = (
            db.execute(
                select(AnnotationHistory)
                .where(AnnotationHistory.image_id == image.id)
                .order_by(AnnotationHistory.version.asc(), AnnotationHistory.id.asc())
            )
            .scalars()
            .all()
        )
        return AnnotationBundleOut(
            image=AnnotationService._image_meta(image),
            annotations=[AnnotationService._to_out(row) for row in rows],
            history=[
                HistoryOut(
                    id=item.id,
                    version=item.version,
                    action=item.action,
                    operator_id=item.operator_id,
                    reject_reason=item.reject_reason,
                    diff=item.diff_json,
                    created_at=item.created_at,
                )
                for item in history
            ],
        )

    # ------------------------------------------------------------
    # 保存（全量替换 + diff）
    # ------------------------------------------------------------

    @staticmethod
    def save(image: Image, dto: AnnotationSaveIn, user: User, db: Session) -> AnnotationBundleOut:
        """保存人工修正：按 id 增删改，写 diff 留痕并推进版本。"""
        existing = AnnotationService._rows(image.id, db)
        by_id = {row.id: row for row in existing}

        for item in dto.annotations:
            if item.id is not None and item.id not in by_id:
                raise AppError(ErrorCode.VALIDATION_ERROR, f"标注 {item.id} 不属于图片 {image.id}")
        AnnotationService._check_categories(image, {item.category_id for item in dto.annotations}, db)

        added: list[dict[str, Any]] = []
        modified: list[dict[str, Any]] = []
        kept_ids: set[int] = set()

        for item in dto.annotations:
            if item.id is None:
                row = Annotation(
                    image_id=image.id,
                    category_id=item.category_id,
                    shape_type=item.shape_type,
                    geometry_json=item.geometry,
                    confidence=item.confidence,
                    source="manual",
                    hidden=item.hidden,
                    creator_id=user.id,
                    provenance_json={
                        "source": "manual",
                        "operator_id": user.id,
                        "schema_version": 1,
                    },
                )
                db.add(row)
                db.flush()
                added.append(_snapshot(row))
                kept_ids.add(row.id)
                continue

            row = by_id[item.id]
            kept_ids.add(row.id)
            before = _snapshot(row)
            changed = (
                row.category_id != item.category_id
                or row.shape_type != item.shape_type
                or row.geometry_json != item.geometry
                or bool(row.hidden) != item.hidden
            )
            if not changed:
                continue
            row.category_id = item.category_id
            row.shape_type = item.shape_type
            row.geometry_json = item.geometry
            row.hidden = item.hidden
            if row.source != "manual":
                # 人工修正自动标注结果：保留原始来源，另记修正者（血缘可回溯）
                provenance = dict(row.provenance_json or {})
                provenance["corrected_by"] = user.id
                row.provenance_json = provenance
            modified.append({"id": row.id, "before": before, "after": _snapshot(row)})

        removed: list[dict[str, Any]] = []
        for row in existing:
            if row.id in kept_ids:
                continue
            removed.append(_snapshot(row))
            db.delete(row)

        diff = {"added": added, "removed": removed, "modified": modified}
        has_change = any(diff.values())
        if has_change:
            AnnotationService.commit_change(image, user, diff, dto.comment, db)
        else:
            db.commit()
            db.refresh(image)

        return AnnotationService.bundle(image, db)

    # ------------------------------------------------------------
    # NMS
    # ------------------------------------------------------------

    @staticmethod
    def nms(image: Image, dto: NmsIn, user: User, db: Session) -> NmsOut:
        """对当前框执行 NMS，删除被抑制的低分框并留痕。"""
        rows = [row for row in AnnotationService._rows(image.id, db) if row.shape_type == "box"]
        if len(rows) < 2:
            return NmsOut(image_id=image.id, kept=len(rows), removed=0, removed_ids=[])

        groups: dict[int, list[Annotation]] = {}
        for row in rows:
            key = row.category_id if dto.category_aware else -1
            groups.setdefault(key, []).append(row)

        removed_ids: list[int] = []
        for group in groups.values():
            boxes = [AnnotationService._abs_box(row, image) for row in group]
            scores = [row.confidence if row.confidence is not None else 1.0 for row in group]
            kept = set(nms_indices(boxes, scores, dto.iou_threshold))
            for index, row in enumerate(group):
                if index not in kept:
                    removed_ids.append(row.id)

        if not removed_ids:
            return NmsOut(image_id=image.id, kept=len(rows), removed=0, removed_ids=[])

        removed_payload = []
        for row in rows:
            if row.id in removed_ids:
                removed_payload.append(_snapshot(row))
                db.delete(row)

        AnnotationService.commit_change(
            image,
            user,
            {"added": [], "removed": removed_payload, "modified": []},
            f"NMS 过滤（iou={dto.iou_threshold}）",
            db,
        )
        kept = db.scalar(
            select(func.count(Annotation.id)).where(Annotation.image_id == image.id)
        )
        return NmsOut(
            image_id=image.id,
            kept=int(kept or 0),
            removed=len(removed_ids),
            removed_ids=removed_ids,
        )

    # ------------------------------------------------------------
    # 状态流转
    # ------------------------------------------------------------

    @staticmethod
    def submit(image: Image, user: User, db: Session) -> ImageStatusOut:
        """提交审核：置 pending_review 并留痕。"""
        if image.annotation_status == "pending_review":
            raise AppError(ErrorCode.REVIEW_STATUS_CONFLICT, "该图片已在待审核队列中")
        count = AnnotationService._count(image.id, db)
        if count == 0:
            raise AppError(ErrorCode.REVIEW_STATUS_CONFLICT, "空标注不可提交审核")

        image.annotation_status = "pending_review"
        db.add(
            AnnotationHistory(
                image_id=image.id,
                version=image.annotation_version or 0,
                operator_id=user.id,
                action="submit",
                diff_json=_empty_diff(),
            )
        )
        db.commit()
        db.refresh(image)
        return ImageStatusOut(
            image_id=image.id,
            annotation_status=image.annotation_status,
            annotation_version=image.annotation_version or 0,
            annotation_count=count,
        )

    @staticmethod
    def review(image: Image, dto: ReviewIn, user: User, db: Session) -> ImageStatusOut:
        """审核通过/驳回（驳回必附原因）。"""
        if image.annotation_status != "pending_review":
            raise AppError(ErrorCode.REVIEW_STATUS_CONFLICT, "仅待审核状态可执行审核")
        if dto.action == "reject" and not (dto.reason and dto.reason.strip()):
            raise AppError(ErrorCode.REJECT_REASON_REQUIRED)

        passed = dto.action == "pass"
        image.annotation_status = "approved" if passed else "rejected"
        # 审核员备注统一进 diff_json.comment（通过时原因选填，不丢信息；驳回另有 reject_reason）
        payload = _empty_diff()
        reason = (dto.reason or "").strip()
        if reason:
            payload["comment"] = reason
        db.add(
            AnnotationHistory(
                image_id=image.id,
                version=image.annotation_version or 0,
                operator_id=user.id,
                action="review_pass" if passed else "review_reject",
                diff_json=payload,
                reject_reason=None if passed else reason,
            )
        )
        db.commit()
        db.refresh(image)
        return ImageStatusOut(
            image_id=image.id,
            annotation_status=image.annotation_status,
            annotation_version=image.annotation_version or 0,
            annotation_count=AnnotationService._count(image.id, db),
        )

    # ------------------------------------------------------------
    # diff / 队列 / 血缘
    # ------------------------------------------------------------

    @staticmethod
    def diff(image_id: int, from_version: int | None, to_version: int | None, db: Session) -> DiffOut:
        """返回指定版本区间的标注 diff（缺省取最近一次**含内容变更**的记录）。

        注意：``submit`` / ``review_pass`` / ``review_reject`` 同样写 history，但它们的
        diff 为空。若朴素取「最近一条记录」，审核台在提交之后永远看不到差异（提交记录
        的 version 与 modify 记录相同且 id 更大）。因此缺省沿时间轴回溯到最近一条有实质
        差异的记录；显式指定 ``to_version`` 时也优先取该版本内的实质差异记录。
        """
        stmt = select(AnnotationHistory).where(AnnotationHistory.image_id == image_id)
        if to_version is not None:
            stmt = stmt.where(AnnotationHistory.version == to_version)
        rows = (
            db.execute(stmt.order_by(AnnotationHistory.version.desc(), AnnotationHistory.id.desc()))
            .scalars()
            .all()
        )
        if not rows:
            raise AppError(ErrorCode.ANNOTATION_NOT_FOUND, "该图片没有可对比的留痕记录")

        row = next((item for item in rows if AnnotationService._has_content(item.diff_json)), rows[0])
        payload = row.diff_json or _empty_diff()
        resolved_from = from_version if from_version is not None else max(0, row.version - 1)
        return DiffOut(
            image_id=image_id,
            from_version=resolved_from,
            to_version=row.version,
            added=payload.get("added", []),
            removed=payload.get("removed", []),
            modified=payload.get("modified", []),
        )

    @staticmethod
    def _has_content(diff: dict[str, Any] | None) -> bool:
        """留痕是否含实质内容变更（submit / review 的留痕为空）。"""
        if not diff:
            return False
        return any(diff.get(key) for key in ("added", "removed", "modified"))

    @staticmethod
    def review_queue(project_id: int, params: PageParams, db: Session) -> Page[ReviewQueueItem]:
        """项目待审核队列（按提交/更新时间升序，先进先审）。"""
        base = (
            select(Image, Dataset)
            .join(Dataset, Dataset.id == Image.dataset_id)
            .where(
                Dataset.project_id == project_id,
                Dataset.deleted_at.is_(None),
                Image.deleted_at.is_(None),
                Image.annotation_status == "pending_review",
            )
        )
        total = db.scalar(
            select(func.count(Image.id))
            .join(Dataset, Dataset.id == Image.dataset_id)
            .where(
                Dataset.project_id == project_id,
                Dataset.deleted_at.is_(None),
                Image.deleted_at.is_(None),
                Image.annotation_status == "pending_review",
            )
        )
        rows = db.execute(
            base.order_by(Image.updated_at.asc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        ).all()

        image_ids = [image.id for image, _ in rows]
        counts: dict[int, int] = {}
        if image_ids:
            counts = dict(
                db.execute(
                    select(Annotation.image_id, func.count(Annotation.id))
                    .where(Annotation.image_id.in_(image_ids))
                    .group_by(Annotation.image_id)
                ).all()
            )
        items = [
            ReviewQueueItem(
                image_id=image.id,
                filename=image.filename,
                dataset_id=dataset.id,
                dataset_name=dataset.name,
                annotation_count=int(counts.get(image.id, 0)),
                annotation_version=image.annotation_version or 0,
                updated_at=image.updated_at,
            )
            for image, dataset in rows
        ]
        return Page[ReviewQueueItem](
            items=items,
            total=int(total or 0),
            page=params.page,
            page_size=params.page_size,
        )

    @staticmethod
    def provenance(image_id: int, db: Session) -> ProvenanceOut:
        """图片 + 标签血缘聚合（F-P0-14）。"""
        image = db.get(Image, image_id)
        if image is None or image.deleted_at is not None:
            raise AppError(ErrorCode.IMAGE_NOT_FOUND)
        rows = AnnotationService._rows(image_id, db)
        history_count = int(
            db.scalar(
                select(func.count(AnnotationHistory.id)).where(AnnotationHistory.image_id == image_id)
            )
            or 0
        )
        return ProvenanceOut(
            image_id=image.id,
            filename=image.filename,
            image_provenance=image.provenance_json,
            annotations=[
                AnnotationProvenanceItem(
                    annotation_id=row.id,
                    source=row.source,
                    confidence=row.confidence,
                    noise_state=row.noise_state,
                    provenance=row.provenance_json,
                )
                for row in rows
            ],
            history_count=history_count,
        )

    # ------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------

    @staticmethod
    def _rows(image_id: int, db: Session) -> list[Annotation]:
        return list(
            db.execute(
                select(Annotation).where(Annotation.image_id == image_id).order_by(Annotation.id)
            )
            .scalars()
            .all()
        )

    @staticmethod
    def _count(image_id: int, db: Session) -> int:
        return int(
            db.scalar(select(func.count(Annotation.id)).where(Annotation.image_id == image_id)) or 0
        )

    @staticmethod
    def _check_categories(image: Image, category_ids: set[int], db: Session) -> None:
        """类别必须属于图片所属项目且启用。"""
        if not category_ids:
            return
        dataset = db.get(Dataset, image.dataset_id)
        if dataset is None or dataset.deleted_at is not None:
            raise AppError(ErrorCode.DATASET_NOT_FOUND)
        rows = (
            db.execute(
                select(Category).where(
                    Category.id.in_(category_ids),
                    Category.project_id == dataset.project_id,
                    Category.deleted_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        if len({row.id for row in rows}) != len(category_ids):
            raise AppError(ErrorCode.CATEGORY_NOT_FOUND, "存在不属于该项目的类别")

    @staticmethod
    def commit_change(
        image: Image,
        user: User,
        diff: dict[str, list[Any]],
        comment: str | None,
        db: Session,
    ) -> None:
        """统一提交内容变更：版本 +1、写 history、必要时回落状态、同步数据集计数。"""
        new_version = (image.annotation_version or 0) + 1
        image.annotation_version = new_version
        if image.annotation_status in _RESET_ON_EDIT:
            image.annotation_status = "unannotated"

        payload = dict(diff)
        if comment:
            payload["comment"] = comment
        db.add(
            AnnotationHistory(
                image_id=image.id,
                version=new_version,
                operator_id=user.id,
                action="modify",
                diff_json=payload,
            )
        )
        AnnotationService._sync_dataset_count(image.dataset_id, db)
        db.commit()
        db.refresh(image)

    @staticmethod
    def _sync_dataset_count(dataset_id: int, db: Session) -> None:
        """同步 dataset.annotation_count（列表页展示，统计接口另行精算）。"""
        dataset = db.get(Dataset, dataset_id)
        if dataset is None:
            return
        dataset.annotation_count = int(
            db.scalar(
                select(func.count(Annotation.id))
                .join(Image, Image.id == Annotation.image_id)
                .where(Image.dataset_id == dataset_id)
            )
            or 0
        )

    @staticmethod
    def _abs_box(row: Annotation, image: Image) -> tuple[float, float, float, float]:
        """归一化中心框 → 绝对像素 xyxy（NMS 用）。"""
        geometry = row.geometry_json or []
        width, height = image.width or 1, image.height or 1
        if len(geometry) == 4 and all(isinstance(item, int | float) for item in geometry):
            xc, yc, box_w, box_h = (float(item) for item in geometry)
            return (
                (xc - box_w / 2) * width,
                (yc - box_h / 2) * height,
                (xc + box_w / 2) * width,
                (yc + box_h / 2) * height,
            )
        points = [point for point in geometry if isinstance(point, list | tuple) and len(point) >= 2]
        if not points:
            return (0.0, 0.0, 0.0, 0.0)
        xs = [float(point[0]) * width for point in points]
        ys = [float(point[1]) * height for point in points]
        return (min(xs), min(ys), max(xs), max(ys))

    @staticmethod
    def _image_meta(image: Image) -> ImageMetaOut:
        return ImageMetaOut(
            id=image.id,
            dataset_id=image.dataset_id,
            filename=image.filename,
            width=image.width,
            height=image.height,
            split=image.split,
            annotation_status=image.annotation_status,
            annotation_version=image.annotation_version or 0,
            is_golden=bool(image.is_golden),
        )

    @staticmethod
    def _to_out(row: Annotation) -> AnnotationOut:
        return AnnotationOut(
            id=row.id,
            image_id=row.image_id,
            category_id=row.category_id,
            category_name=row.category.name if row.category else "",
            shape_type=row.shape_type,
            geometry=row.geometry_json,
            confidence=row.confidence,
            source=row.source,
            hidden=bool(row.hidden),
            noise_state=row.noise_state,
            provenance=row.provenance_json,
        )
