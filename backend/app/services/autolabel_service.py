"""VLM 自动标注与 SAM2.1 掩码精修（规格 F-P0-03 / F-P0-04 / F-P0-14 / §11.4）。

自动标注链路：
    ontology（类别 → 文本提示）→ 引擎检测（绝对 xyxy）→ 归一化 → NMS →
    写 annotation（source=vlm_*, 带 confidence + provenance）→ image 状态置 auto_generated。

约束：
- 默认**排除金标准样本**（规格 §5.4：自动标注/训练划分/导出均默认排除）；
- 默认**跳过已有标注的图片**，``overwrite=true`` 才覆盖，避免误删人工成果；
- 引擎不可用时直接 503（不静默降级，规格 §12.8）。
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode
from app.engine.base import Detection
from app.engine.model_pool import get_detection_engine, get_segmentation_engine
from app.engine.nms import nms_indices
from app.models.annotation import Annotation
from app.models.dataset import Category, Dataset, Image
from app.models.user import User
from app.schemas.autolabel import (
    AutoAnnotateIn,
    AutoAnnotateOut,
    AutoPreviewItem,
    SamMaskIn,
    SamMaskOut,
)
from app.services.annotation_service import AnnotationService, _snapshot
from app.services.image_service import ImageService

_SCHEMA_VERSION = 1
# 引擎 → annotation.source 枚举值（规格 §10.4 ck_ann_source）
_SOURCE_BY_ENGINE = {
    "rex_omni": "vlm_rex",
    "locate_anything": "vlm_locate",
    "stub": "vlm_rex",
}


class AutoLabelService:
    """批量自动标注服务。"""

    @staticmethod
    def auto_annotate(
        dataset: Dataset,
        dto: AutoAnnotateIn,
        user: User,
        db: Session,
    ) -> AutoAnnotateOut:
        """对数据集批量执行 VLM 自动标注。"""
        settings = get_settings()
        started = time.monotonic()

        engine = get_detection_engine(dto.engine)
        ontology, category_by_name = AutoLabelService._resolve_ontology(dataset, dto, db)
        source = _SOURCE_BY_ENGINE.get(engine.name, "vlm_rex")
        engine_mode = "stub" if engine.name == "stub" else "real"

        stmt = select(Image).where(Image.dataset_id == dataset.id, Image.deleted_at.is_(None))
        if not dto.include_golden:
            stmt = stmt.where(Image.is_golden.is_(False))
        images = list(db.execute(stmt.order_by(Image.id)).scalars().all())

        annotated_ids: set[int] = set()
        if not dto.overwrite and images:
            annotated_ids = set(
                db.execute(
                    select(Annotation.image_id)
                    .where(Annotation.image_id.in_([image.id for image in images]))
                    .group_by(Annotation.image_id)
                )
                .scalars()
                .all()
            )

        limit = dto.max_images or settings.auto_annotate_max_images
        candidates = [image for image in images if dto.overwrite or image.id not in annotated_ids][:limit]

        created = 0
        removed = 0
        processed = 0
        skipped = 0
        errors: list[str] = []
        preview: list[AutoPreviewItem] = []

        for image in candidates:
            try:
                # 统一走 resolve_file：兼容历史相对路径并拦截越界（与取图端点同源）
                source_path = str(ImageService.resolve_file(image))
                detections = engine.detect(source_path, ontology, dto.conf_threshold)
            except AppError as exc:
                if exc.code in (ErrorCode.ENGINE_UNAVAILABLE, ErrorCode.MODEL_LOAD_OOM):
                    db.rollback()
                    raise
                errors.append(f"{image.filename}: {exc.message}")
                skipped += 1
                continue
            except Exception as exc:  # noqa: BLE001 - 单图失败不阻断批处理
                errors.append(f"{image.filename}: {exc}")
                skipped += 1
                continue

            prepared = AutoLabelService._prepare(detections, ontology, category_by_name, image)
            if dto.apply_nms:
                prepared = AutoLabelService._apply_nms(prepared, image, dto.iou_threshold)

            # 预跑：只统计不落库（不写标注、不动图片状态、不清空既有标注）
            if dto.dry_run:
                preview.append(
                    AutoPreviewItem(
                        image_id=image.id,
                        filename=image.filename,
                        boxes=len(prepared),
                        avg_confidence=(
                            round(sum(item[2] for item in prepared) / len(prepared), 4) if prepared else None
                        ),
                    )
                )
                if prepared:
                    processed += 1
                else:
                    skipped += 1
                continue

            if dto.overwrite:
                removed += AutoLabelService._clear(image.id, db)

            if not prepared:
                skipped += 1
                continue

            for category_id, box, confidence in prepared:
                db.add(
                    Annotation(
                        image_id=image.id,
                        category_id=category_id,
                        shape_type="box",
                        geometry_json=box,
                        confidence=confidence,
                        source=source,
                        nms_applied=dto.apply_nms,
                        creator_id=user.id,
                        provenance_json={
                            "source": source,
                            "engine": engine.name,
                            "model": engine.version,
                            "engine_mode": engine_mode,
                            "params": {
                                "imgsz": settings.inference_imgsz,
                                "conf_threshold": dto.conf_threshold,
                                "iou_threshold": dto.iou_threshold,
                                "apply_nms": dto.apply_nms,
                                "ontology_version": _SCHEMA_VERSION,
                            },
                            "operator_id": user.id,
                            "pipeline": [{"stage": "detect", "source": source, "confidence": confidence}],
                        },
                    )
                )
                created += 1

            image.annotation_status = "auto_generated"
            image.annotation_version = (image.annotation_version or 0) + 1
            processed += 1
            db.commit()

        if processed and not dto.dry_run:
            AutoLabelService._sync_dataset(dataset, db)
            db.commit()

        return AutoAnnotateOut(
            dataset_id=dataset.id,
            engine=engine.name,
            engine_version=engine.version,
            engine_mode=engine_mode,
            images_total=len(images),
            images_processed=processed,
            images_skipped=max(0, len(images) - processed),
            annotations_created=created,
            annotations_removed=removed,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            dry_run=dto.dry_run,
            preview=preview,
            errors=errors[:20],
        )

    # ------------------------------------------------------------

    @staticmethod
    def _resolve_ontology(
        dataset: Dataset,
        dto: AutoAnnotateIn,
        db: Session,
    ) -> tuple[dict[str, str], dict[str, Category]]:
        """解析 ontology：类别名 → 文本提示，并返回按名索引的类别。"""
        categories = (
            db.execute(
                select(Category).where(
                    Category.project_id == dataset.project_id,
                    Category.deleted_at.is_(None),
                    Category.enabled.is_(True),
                )
            )
            .scalars()
            .all()
        )
        category_by_name = {category.name: category for category in categories}
        if not category_by_name:
            raise AppError(ErrorCode.VALIDATION_ERROR, "项目未配置可用类别，无法自动标注")

        if dto.ontology:
            unknown = [name for name in dto.ontology if name not in category_by_name]
            if unknown:
                raise AppError(
                    ErrorCode.ONTOLOGY_CATEGORY_MISSING,
                    f"ontology 含未定义类别：{'、'.join(unknown)}",
                )
            ontology = {name: prompt for name, prompt in dto.ontology.items()}
        else:
            ontology = {name: name for name in category_by_name}
        return ontology, category_by_name

    @staticmethod
    def _prepare(
        detections: list[Detection],
        ontology: dict[str, str],
        category_by_name: dict[str, Category],
        image: Image,
    ) -> list[tuple[int, list[float], float]]:
        """检测结果 → (category_id, 归一化框, 置信度)，按提示文本回映类别。"""
        prompt_to_category = {prompt.strip().lower(): name for name, prompt in ontology.items()}
        output: list[tuple[int, list[float], float]] = []
        for detection in detections:
            category_name = prompt_to_category.get(detection.label.strip().lower())
            if category_name is None:
                continue
            category = category_by_name.get(category_name)
            if category is None:
                continue
            box = detection.to_normalized_box(image.width, image.height)
            if box is None:
                continue
            output.append((category.id, box, round(float(detection.confidence), 4)))
        return output

    @staticmethod
    def _apply_nms(
        items: list[tuple[int, list[float], float]],
        image: Image,
        iou_threshold: float,
    ) -> list[tuple[int, list[float], float]]:
        """同类内 NMS（绝对像素计算，保留高分框）。"""
        grouped: dict[int, list[int]] = {}
        for index, (category_id, _box, _confidence) in enumerate(items):
            grouped.setdefault(category_id, []).append(index)

        keep: set[int] = set()
        for indices in grouped.values():
            boxes = [AutoLabelService._abs_box(items[index][1], image) for index in indices]
            scores = [items[index][2] for index in indices]
            for offset in nms_indices(boxes, scores, iou_threshold):
                keep.add(indices[offset])
        return [item for index, item in enumerate(items) if index in keep]

    @staticmethod
    def _abs_box(box: list[float], image: Image) -> tuple[float, float, float, float]:
        """归一化中心框 → 绝对 xyxy。"""
        width, height = image.width or 1, image.height or 1
        xc, yc, box_w, box_h = (float(value) for value in box)
        return (
            (xc - box_w / 2) * width,
            (yc - box_h / 2) * height,
            (xc + box_w / 2) * width,
            (yc + box_h / 2) * height,
        )

    @staticmethod
    def _clear(image_id: int, db: Session) -> int:
        """清空图片既有标注（overwrite 模式）。"""
        count = int(
            db.scalar(select(func.count(Annotation.id)).where(Annotation.image_id == image_id)) or 0
        )
        db.execute(delete(Annotation).where(Annotation.image_id == image_id))
        return count

    @staticmethod
    def _sync_dataset(dataset: Dataset, db: Session) -> None:
        """同步数据集标注计数与状态。"""
        dataset.annotation_count = int(
            db.scalar(
                select(func.count(Annotation.id))
                .join(Image, Image.id == Annotation.image_id)
                .where(Image.dataset_id == dataset.id)
            )
            or 0
        )
        if dataset.status == 1 and dataset.annotation_count:
            dataset.status = 2


class SamRefineService:
    """SAM2.1 掩码精修服务（框 → Mask 多边形）。"""

    @staticmethod
    def refine(dataset: Dataset, dto: SamMaskIn, user: User, db: Session) -> SamMaskOut:
        """对指定框执行掩码精修；已有标注原地升级为多边形。"""
        image = db.get(Image, dto.image_id)
        if image is None or image.deleted_at is not None:
            raise AppError(ErrorCode.IMAGE_NOT_FOUND)
        if image.dataset_id != dataset.id:
            raise AppError(ErrorCode.VALIDATION_ERROR, "图片不属于该数据集")

        engine = get_segmentation_engine()
        width, height = image.width or 0, image.height or 0
        if width <= 0 or height <= 0:
            raise AppError(ErrorCode.INFERENCE_FAILED, "图片尺寸不可用，无法精修")

        rows: list[Annotation] = []
        if dto.annotation_ids:
            rows = list(
                db.execute(
                    select(Annotation).where(
                        Annotation.id.in_(dto.annotation_ids),
                        Annotation.image_id == image.id,
                    )
                )
                .scalars()
                .all()
            )
            if len(rows) != len(set(dto.annotation_ids)):
                raise AppError(ErrorCode.ANNOTATION_NOT_FOUND, "存在不属于该图片的标注")
            rows = [row for row in rows if len(row.geometry_json or []) == 4]
        else:
            rows = [
                row
                for row in db.execute(
                    select(Annotation).where(Annotation.image_id == image.id).order_by(Annotation.id)
                )
                .scalars()
                .all()
                if len(row.geometry_json or []) == 4
            ]

        boxes: list[tuple[float, float, float, float]] = []
        for row in rows:
            boxes.append(AutoLabelService._abs_box(row.geometry_json, image))

        extra = dto.boxes or []
        for box in extra:
            boxes.append(AutoLabelService._abs_box(box, image))

        if not boxes:
            return SamMaskOut(image_id=image.id, refined=0, extra_refined=0, skipped=0, polygons=[])

        masks = engine.segment(image.file_path, boxes)
        if len(masks) < len(boxes):
            masks = list(masks) + [None] * (len(boxes) - len(masks))  # type: ignore[list-item]

        modified: list[dict[str, Any]] = []
        polygons: list[dict[str, Any]] = []
        refined = 0
        extra_refined = 0
        skipped = 0

        for index, row in enumerate(rows):
            mask = masks[index]
            if mask is None or len(mask.polygon) < 3:
                skipped += 1
                continue
            before = _snapshot(row)
            provenance = dict(row.provenance_json or {})
            pipeline = list(provenance.get("pipeline") or [])
            pipeline.append(
                {
                    "stage": "mask",
                    "engine": engine.name,
                    "model": engine.version,
                    "from_source": row.source,
                    "score": round(float(mask.score), 4),
                    "operator_id": user.id,
                }
            )
            provenance["pipeline"] = pipeline
            row.shape_type = "polygon"
            row.geometry_json = mask.polygon
            row.source = "sam21"
            row.provenance_json = provenance
            modified.append({"id": row.id, "before": before, "after": _snapshot(row)})
            refined += 1
            polygons.append({"annotation_id": row.id, "points": len(mask.polygon)})

        for offset, box in enumerate(extra):
            mask = masks[len(rows) + offset]
            if mask is None or len(mask.polygon) < 3:
                skipped += 1
                continue
            extra_refined += 1
            polygons.append({"annotation_id": None, "box": box, "points": len(mask.polygon), "geometry": mask.polygon})

        if modified:
            AnnotationService.commit_change(
                image,
                user,
                {"added": [], "removed": [], "modified": modified},
                f"SAM2.1 掩码精修（{refined} 条）",
                db,
            )
        else:
            db.commit()

        return SamMaskOut(
            image_id=image.id,
            refined=refined,
            extra_refined=extra_refined,
            skipped=skipped,
            polygons=polygons,
        )
