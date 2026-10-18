"""ORM 汇总：导入全部模型，使 ``Base.metadata`` 覆盖 M1+M2 的 14 张表。

Alembic autogenerate 依赖本模块的完整导入（设计 §1.8）。
training_task / training_queue / model_version / pipeline 四表随 M3 revision 0002 落地，
本包**不包含**对应模型（设计 §3.1 用户裁决 2026-10-18）。
"""

from app.models.annotation import Annotation, AnnotationHistory
from app.models.base import Base, BaseCreatedMixin, BaseMixin
from app.models.dataset import Category, Dataset, Image, SchemaMigration
from app.models.golden import GoldenSetSample
from app.models.project import Project, ProjectMember
from app.models.snapshot import DatasetSnapshot
from app.models.user import RefreshToken, Role, User, UserRole

__all__ = [
    "Annotation",
    "AnnotationHistory",
    "Base",
    "BaseCreatedMixin",
    "BaseMixin",
    "Category",
    "Dataset",
    "DatasetSnapshot",
    "GoldenSetSample",
    "Image",
    "Project",
    "ProjectMember",
    "RefreshToken",
    "Role",
    "SchemaMigration",
    "User",
    "UserRole",
]
