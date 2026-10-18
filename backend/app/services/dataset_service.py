"""数据集服务：数据集 CRUD、统计、split（设计 §3.6 / 规格 §11.3）。

上传/导入/导出/快照随 T03 补齐；``source_path`` 按存储分层约定
``projects/{project_id}/datasets/{dataset_id}`` 生成（T03 的 storage/layout.py 将接管）。
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.models.annotation import Annotation
from app.models.dataset import KINDS, Category, Dataset, Image
from app.schemas.common import Page, PageParams
from app.schemas.dataset import (
    CategoryCount,
    DatasetCreate,
    DatasetOut,
    DatasetStats,
    DatasetUpdate,
)


class DatasetService:
    """数据集域服务。"""

    @staticmethod
    def create(project_id: int, dto: DatasetCreate, db: Session) -> DatasetOut:
        """创建数据集（成员校验在 API 层）。"""
        if dto.kind not in KINDS:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"kind 仅支持：{' / '.join(KINDS)}")
        dataset = Dataset(
            project_id=project_id,
            name=dto.name,
            kind=dto.kind,
            source_path="",  # flush 后回填
            status=1,
        )
        db.add(dataset)
        db.flush()
        dataset.source_path = f"projects/{project_id}/datasets/{dataset.id}"
        db.commit()
        db.refresh(dataset)
        return DatasetService._to_out(dataset, DatasetService.compute_stats(dataset.id, db))

    @staticmethod
    def list_for_project(project_id: int, params: PageParams, db: Session) -> Page[DatasetOut]:
        """项目下数据集列表（成员校验在 API 层）。"""
        total = db.scalar(
            select(func.count(Dataset.id)).where(
                Dataset.project_id == project_id,
                Dataset.deleted_at.is_(None),
            )
        )
        datasets = (
            db.execute(
                select(Dataset)
                .where(Dataset.project_id == project_id, Dataset.deleted_at.is_(None))
                .order_by(Dataset.id.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
            .scalars()
            .all()
        )
        items = [
            DatasetService._to_out(d, DatasetService.compute_stats(d.id, db)) for d in datasets
        ]
        return Page[DatasetOut](
            items=items,
            total=total or 0,
            page=params.page,
            page_size=params.page_size,
        )

    @staticmethod
    def detail(dataset_id: int, db: Session) -> DatasetOut:
        """数据集详情（加载 + 统计；成员校验在 API 依赖层完成）。"""
        dataset = DatasetService._get_or_404(dataset_id, db)
        return DatasetService._to_out(dataset, DatasetService.compute_stats(dataset_id, db))

    @staticmethod
    def update(dataset_id: int, dto: DatasetUpdate, db: Session) -> DatasetOut:
        """编辑数据集（名称 / 划分比例 / 状态）。"""
        dataset = DatasetService._get_or_404(dataset_id, db)
        if dto.name is not None:
            dataset.name = dto.name
        if dto.split_ratio is not None:
            dataset.split_ratio = dto.split_ratio
        if dto.status is not None:
            dataset.status = dto.status
        db.commit()
        db.refresh(dataset)
        return DatasetService._to_out(dataset, DatasetService.compute_stats(dataset.id, db))

    @staticmethod
    def delete(dataset_id: int, db: Session) -> None:
        """逻辑删除数据集。"""
        dataset = DatasetService._get_or_404(dataset_id, db)
        dataset.deleted_at = func.now()
        db.commit()

    @staticmethod
    def compute_stats(dataset_id: int, db: Session) -> DatasetStats:
        """数据集统计：文件数 / 标注数 / 类别分布 / 空标注样本数。"""
        file_count = db.scalar(
            select(func.count(Image.id)).where(Image.dataset_id == dataset_id)
        )
        annotation_count = db.scalar(
            select(func.count(Annotation.id))
            .join(Image, Image.id == Annotation.image_id)
            .where(Image.dataset_id == dataset_id)
        )
        distribution_rows = db.execute(
            select(Category.id, Category.name, func.count(Annotation.id))
            .join(Annotation, Annotation.category_id == Category.id)
            .join(Image, Image.id == Annotation.image_id)
            .where(Image.dataset_id == dataset_id)
            .group_by(Category.id, Category.name)
            .order_by(func.count(Annotation.id).desc())
        ).all()
        empty_annotation_count = db.scalar(
            select(func.count(Image.id))
            .outerjoin(Annotation, Annotation.image_id == Image.id)
            .where(Image.dataset_id == dataset_id, Annotation.id.is_(None))
        )
        return DatasetStats(
            file_count=file_count or 0,
            annotation_count=annotation_count or 0,
            category_distribution=[
                CategoryCount(category_id=category_id, name=name, count=count)
                for category_id, name, count in distribution_rows
            ],
            empty_annotation_count=empty_annotation_count or 0,
        )

    # ------------------------------------------------------------

    @staticmethod
    def _get_or_404(dataset_id: int, db: Session) -> Dataset:
        dataset = db.get(Dataset, dataset_id)
        if dataset is None or dataset.deleted_at is not None:
            raise AppError(ErrorCode.DATASET_NOT_FOUND)
        return dataset

    @staticmethod
    def _to_out(dataset: Dataset, stats: DatasetStats) -> DatasetOut:
        return DatasetOut(
            id=dataset.id,
            project_id=dataset.project_id,
            name=dataset.name,
            kind=dataset.kind,
            source_path=dataset.source_path,
            file_count=stats.file_count,
            annotation_count=stats.annotation_count,
            split_ratio=dataset.split_ratio,
            status=dataset.status,
            stats=stats,
            created_at=dataset.created_at,
            updated_at=dataset.updated_at,
        )
