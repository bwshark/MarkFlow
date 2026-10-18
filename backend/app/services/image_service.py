"""图片素材服务：工作台列表与二进制取图（规格 §11.4）。

画布需要「文件内容」而非元数据：``resolve_file`` 把库内 ``file_path``
解析为磁盘路径，并强制限定在存储根目录内（防篡改 / 防路径穿越）。
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.storage import storage_root
from app.models.annotation import Annotation
from app.models.dataset import Image
from app.schemas.common import Page, PageParams
from app.schemas.image import ImageListItemOut

_IMAGE_STATUS = {"unannotated", "pending_review", "approved", "rejected", "auto_generated"}


class ImageService:
    """图片列表与文件解析。"""

    @staticmethod
    def list_for_dataset(
        dataset_id: int,
        params: PageParams,
        db: Session,
        status: str | None = None,
        keyword: str | None = None,
    ) -> Page[ImageListItemOut]:
        """数据集下图片列表（按 id 升序，支持状态过滤与文件名模糊搜索）。"""
        counts = (
            select(Annotation.image_id.label("image_id"), func.count(Annotation.id).label("cnt"))
            .where(Annotation.deleted_at.is_(None))
            .group_by(Annotation.image_id)
            .subquery()
        )

        conditions = [Image.dataset_id == dataset_id, Image.deleted_at.is_(None)]
        if status:
            wanted = [item.strip() for item in status.split(",") if item.strip()]
            invalid = [item for item in wanted if item not in _IMAGE_STATUS]
            if invalid:
                raise AppError(ErrorCode.VALIDATION_ERROR, f"未知的 annotation_status：{invalid[0]}")
            if wanted:
                conditions.append(Image.annotation_status.in_(wanted))
        if keyword:
            conditions.append(Image.filename.ilike(f"%{keyword.strip()}%"))

        total = db.scalar(select(func.count(Image.id)).where(*conditions)) or 0
        rows = db.execute(
            select(Image, func.coalesce(counts.c.cnt, 0))
            .outerjoin(counts, counts.c.image_id == Image.id)
            .where(*conditions)
            .order_by(Image.id.asc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        ).all()

        items = [
            ImageListItemOut(
                id=image.id,
                dataset_id=image.dataset_id,
                filename=image.filename,
                width=image.width,
                height=image.height,
                file_size=image.file_size,
                split=image.split,
                annotation_status=image.annotation_status,
                annotation_version=image.annotation_version,
                annotation_count=int(count),
                is_golden=image.is_golden,
                created_at=image.created_at,
            )
            for image, count in rows
        ]
        return Page(items=items, total=int(total), page=params.page, page_size=params.page_size)

    @staticmethod
    def detail(image: Image, db: Session) -> ImageListItemOut:
        """单图元信息（含标注数）。"""
        count = (
            db.scalar(
                select(func.count(Annotation.id)).where(
                    Annotation.image_id == image.id,
                    Annotation.deleted_at.is_(None),
                )
            )
            or 0
        )
        return ImageListItemOut(
            id=image.id,
            dataset_id=image.dataset_id,
            filename=image.filename,
            width=image.width,
            height=image.height,
            file_size=image.file_size,
            split=image.split,
            annotation_status=image.annotation_status,
            annotation_version=image.annotation_version,
            annotation_count=int(count),
            is_golden=image.is_golden,
            created_at=image.created_at,
        )

    @staticmethod
    def resolve_file(image: Image) -> Path:
        """把 ``image.file_path`` 解析为受信任的磁盘路径。

        兼容三种历史写法：绝对路径、相对启动目录的 ``storage/...``、
        相对存储根的 ``projects/...``。最终路径必须位于存储根目录之内，
        否则视为篡改并拒绝（PATH_TRAVERSAL_BLOCKED）。
        """
        raw = Path(image.file_path)
        root = storage_root()
        candidates: list[Path] = []
        if raw.is_absolute():
            candidates.append(raw)
        else:
            candidates.append(Path.cwd() / raw)  # 相对启动目录（历史数据）
            candidates.append(root / raw)  # 相对存储根
            if raw.parts and raw.parts[0] == root.name:  # storage/storage/... 去重
                candidates.append(root / Path(*raw.parts[1:]))

        for candidate in candidates:
            path = candidate.resolve()
            if path != root and root not in path.parents:
                continue
            if path.is_file():
                return path

        # 所有候选都越界 → 视为路径穿越；否则是文件确实缺失
        if all(
            (candidate.resolve() != root and root not in candidate.resolve().parents)
            for candidate in candidates
        ):
            raise AppError(ErrorCode.PATH_TRAVERSAL_BLOCKED)
        raise AppError(ErrorCode.IMAGE_NOT_FOUND, f"素材文件已丢失：{image.filename}")
