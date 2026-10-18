"""类别字典服务：列表/新增/重命名/禁用（设计 §3.6 / 规格 §11.4）。

重命名触发 ``schema_migration`` 业务迁移记录（规格 §6.3：与 Alembic 分层互不越界）；
合并（annotation 重指派）随 T04 标注服务落地。
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.models.dataset import Category, SchemaMigration
from app.models.user import User
from app.schemas.category import CategoryCreate, CategoryOut, CategoryUpdate


class CategoryService:
    """类别字典服务。"""

    @staticmethod
    def list_for_project(project_id: int, db: Session) -> list[CategoryOut]:
        """项目类别列表（含禁用，按创建序）。"""
        categories = (
            db.execute(
                select(Category)
                .where(Category.project_id == project_id, Category.deleted_at.is_(None))
                .order_by(Category.id)
            )
            .scalars()
            .all()
        )
        return [CategoryService._to_out(c) for c in categories]

    @staticmethod
    def create(dto: CategoryCreate, db: Session) -> CategoryOut:
        """新增类别（同项目名称唯一）。

        Raises:
            AppError: 同项目下类别名已存在（4005）。
        """
        exists = db.execute(
            select(Category.id).where(
                Category.project_id == dto.project_id,
                Category.name == dto.name,
                Category.deleted_at.is_(None),
            )
        ).first()
        if exists:
            raise AppError(ErrorCode.CATEGORY_ALREADY_EXISTS)
        category = Category(
            project_id=dto.project_id,
            name=dto.name,
            supercategory=dto.supercategory,
            color=dto.color,
            enabled=True,
        )
        db.add(category)
        db.commit()
        db.refresh(category)
        return CategoryService._to_out(category)

    @staticmethod
    def update(
        category_id: int, dto: CategoryUpdate, operator: User, db: Session
    ) -> CategoryOut:
        """重命名/改色/启用禁用（重命名写 schema_migration 记录）。"""
        category = CategoryService._get_or_404(category_id, db)
        old_name = category.name
        if dto.name is not None and dto.name != old_name:
            duplicate = db.execute(
                select(Category.id).where(
                    Category.project_id == category.project_id,
                    Category.name == dto.name,
                    Category.deleted_at.is_(None),
                    Category.id != category.id,
                )
            ).first()
            if duplicate:
                raise AppError(ErrorCode.CATEGORY_ALREADY_EXISTS)
            category.name = dto.name
            db.add(
                SchemaMigration(
                    project_id=category.project_id,
                    from_schema={"categories": [old_name]},
                    to_schema={"categories": [dto.name]},
                    migration_map={old_name: dto.name},
                    operator_id=operator.id,
                )
            )
        if dto.supercategory is not None:
            category.supercategory = dto.supercategory
        if dto.color is not None:
            category.color = dto.color
        if dto.enabled is not None:
            category.enabled = dto.enabled
        db.commit()
        db.refresh(category)
        return CategoryService._to_out(category)

    @staticmethod
    def delete(category_id: int, db: Session) -> None:
        """逻辑删除类别。"""
        category = CategoryService._get_or_404(category_id, db)
        category.deleted_at = datetime.now(UTC)
        db.commit()

    # ------------------------------------------------------------

    @staticmethod
    def _get_or_404(category_id: int, db: Session) -> Category:
        category = db.get(Category, category_id)
        if category is None or category.deleted_at is not None:
            raise AppError(ErrorCode.CATEGORY_NOT_FOUND)
        return category

    @staticmethod
    def _to_out(category: Category) -> CategoryOut:
        return CategoryOut(
            id=category.id,
            project_id=category.project_id,
            name=category.name,
            supercategory=category.supercategory,
            color=category.color,
            enabled=category.enabled,
            created_at=category.created_at,
        )
