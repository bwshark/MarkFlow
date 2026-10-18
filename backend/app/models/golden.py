"""金标准域 ORM：golden_set_sample（规格 §10.9 / §5）。

金标准样本：双盲标注（annotator_a/b）→ 仲裁（arbitrated_by）→ 冻结（frozen）；
``frozen`` 后仅允许增补不允许修改/删除（设计 §8.2 关键流转规则，状态机守卫随 T04 落地）。
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseCreatedMixin
from app.models.dataset import Image
from app.models.project import Project


class GoldenSetSample(BaseCreatedMixin, Base):
    """金标准样本表（v2.0 新增，双盲标注+仲裁+冻结）。"""

    __tablename__ = "golden_set_sample"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'arbitrated', 'frozen')",
            name="ck_golden_status",
        ),
        UniqueConstraint("image_id", name="uk_golden_image"),
        {"comment": "金标准样本表（v2.0 新增，双盲标注+仲裁+冻结）"},
    )

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("project.id", name="fk_golden_project"),
        comment="项目 ID",
    )
    image_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("image.id", name="fk_golden_image"),
        comment="图片 ID",
    )
    annotator_a_id: Mapped[int | None] = mapped_column(BigInteger, comment="双盲标注员 A")
    annotator_b_id: Mapped[int | None] = mapped_column(BigInteger, comment="双盲标注员 B")
    arbitrated_by: Mapped[int | None] = mapped_column(
        BigInteger,
        comment="仲裁合并人（质量工程师）",
    )
    kappa: Mapped[float | None] = mapped_column(Float, comment="该样本两人一致性（样本级）")
    status: Mapped[str] = mapped_column(
        Text,
        server_default=text("'draft'"),
        comment="冻结后不可修改",
    )
    frozen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="冻结时间",
    )

    project: Mapped["Project"] = relationship(lazy="selectin")
    image: Mapped["Image"] = relationship(lazy="selectin")
