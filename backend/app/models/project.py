"""项目域 ORM：project / project_member（规格 §10.2）。

- ``task_type`` 创建时锁定（F-P0-01）：detection / segmentation，之后任何接口不可改；
- ``project_member.role_code`` 项目内角色，优先级高于全局角色（规格 §10.2 注释）；
  项目创建者自动成为成员且角色为 ADMIN。
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseCreatedMixin, BaseMixin
from app.models.user import User

# 任务类型枚举（创建锁定，F-P0-01）
TASK_TYPES: tuple[str, ...] = ("detection", "segmentation")


class Project(BaseMixin, Base):
    """项目表。"""

    __tablename__ = "project"
    __table_args__ = (
        CheckConstraint(
            "task_type IN ('detection', 'segmentation')",
            name="ck_project_task_type",
        ),
        Index("idx_project_owner", "owner_user_id"),
        {"comment": "项目表"},
    )

    name: Mapped[str] = mapped_column(String(128), comment="项目名")
    description: Mapped[str | None] = mapped_column(String(512), comment="项目描述")
    task_type: Mapped[str] = mapped_column(Text, comment="🔧 创建时锁定任务类型")
    status: Mapped[int] = mapped_column(
        SmallInteger,
        server_default=text("1"),
        comment="1=进行中 2=归档",
    )
    storage_path: Mapped[str] = mapped_column(String(512), comment="项目素材根目录")
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("user.id", name="fk_proj_owner"),
        comment="创建人",
    )

    owner: Mapped["User"] = relationship(lazy="selectin")
    members: Mapped[list["ProjectMember"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class ProjectMember(BaseCreatedMixin, Base):
    """项目成员表（项目隔离）。"""

    __tablename__ = "project_member"
    __table_args__ = (
        CheckConstraint(
            "role_code IN ('ANNOTATOR', 'REVIEWER', 'TRAINER', 'QUALITY_ENGINEER', 'ADMIN')",
            name="ck_pm_role_code",
        ),
        UniqueConstraint("project_id", "user_id", name="uk_pm_project_user"),
        {"comment": "项目成员表（项目隔离）"},
    )

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("project.id", name="fk_pm_project"),
        comment="项目 ID",
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("user.id", name="fk_pm_user"),
        comment="用户 ID",
    )
    role_code: Mapped[str] = mapped_column(
        Text,
        comment="项目内角色，优先级高于全局角色（QUALITY_ENGINEER 为 v2.0 新增）",
    )

    project: Mapped["Project"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(lazy="selectin")
