"""用户与权限域 ORM：user / role / user_role / refresh_token（规格 §10.1）。

全局角色（``role.code``）：ANNOTATOR / REVIEWER / TRAINER / QUALITY_ENGINEER / ADMIN。
项目内角色见 ``project.py`` 的 ``ProjectMember.role_code``（优先级高于全局角色）。
"""

from datetime import datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseCreatedMixin, BaseMixin

# 全局角色 code 全集（规格 §1.3 / §10.1；QUALITY_ENGINEER 为 v2.0 新增）。
# 项目内角色（project_member.role_code）与之同集合，优先级高于全局角色（规格 §10.2）。
ROLE_CODES: tuple[str, ...] = (
    "ANNOTATOR",
    "REVIEWER",
    "TRAINER",
    "QUALITY_ENGINEER",
    "ADMIN",
)


class User(BaseMixin, Base):
    """用户表。"""

    __tablename__ = "user"
    __table_args__ = (
        UniqueConstraint("username", name="uk_user_username"),
        Index("idx_user_status", "status"),
        {"comment": "用户表"},
    )

    username: Mapped[str] = mapped_column(String(64), comment="登录名")
    password_hash: Mapped[str] = mapped_column(String(255), comment="bcrypt 哈希")
    display_name: Mapped[str] = mapped_column(String(64), comment="显示名")
    email: Mapped[str | None] = mapped_column(String(128), comment="邮箱")
    status: Mapped[int] = mapped_column(
        SmallInteger,
        server_default=text("1"),
        comment="1=启用 0=禁用",
    )

    user_roles: Mapped[list["UserRole"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )

    @property
    def role_codes(self) -> list[str]:
        """全局角色 code 列表。"""
        return [ur.role.code for ur in self.user_roles]


class Role(BaseCreatedMixin, Base):
    """角色表。"""

    __tablename__ = "role"
    __table_args__ = (
        UniqueConstraint("code", name="uk_role_code"),
        {"comment": "角色表"},
    )

    code: Mapped[str] = mapped_column(
        String(32),
        comment="ANNOTATOR/REVIEWER/TRAINER/QUALITY_ENGINEER/ADMIN（QUALITY_ENGINEER 为 v2.0 新增）",
    )
    name: Mapped[str] = mapped_column(String(64), comment="角色显示名")
    description: Mapped[str | None] = mapped_column(String(255), comment="角色说明")

    user_roles: Mapped[list["UserRole"]] = relationship(back_populates="role", lazy="selectin")


class UserRole(BaseCreatedMixin, Base):
    """用户角色关联表。"""

    __tablename__ = "user_role"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uk_user_role"),
        {"comment": "用户角色关联表"},
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("user.id", name="fk_ur_user"),
        comment="用户 ID",
    )
    role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("role.id", name="fk_ur_role"),
        comment="角色 ID",
    )

    user: Mapped["User"] = relationship(back_populates="user_roles")
    role: Mapped["Role"] = relationship(back_populates="user_roles")


class RefreshToken(Base):
    """刷新令牌表（sha256 存哈希，登出即吊销；无 created_at，规格 §10.1）。"""

    __tablename__ = "refresh_token"
    __table_args__ = (
        Index("idx_rt_user", "user_id"),
        {"comment": "刷新令牌表"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(start=1, increment=1),
        primary_key=True,
        comment="主键",
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("user.id", name="fk_rt_user"),
        comment="用户 ID",
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), comment="sha256(token)")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), comment="过期时间")
    revoked: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("FALSE"),
        comment="是否已吊销",
    )

    user: Mapped["User"] = relationship(back_populates="refresh_tokens")
