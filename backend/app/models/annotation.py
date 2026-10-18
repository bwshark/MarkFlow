"""标注审核域 ORM：annotation / annotation_history（规格 §10.4）。

- ``annotation`` 为索引层记录：几何以归一化坐标冗余于 ``geometry_json``
  （box=[xc,yc,w,h] 或 polygon 顶点数组，规格 §10.4 / 设计 §8.6），详细内容落 JSON 文件；
- ``confidence`` / ``provenance_json`` / ``noise_state`` 为 v2.0 置信度与血缘最小闭环字段（F-P0-14）；
- 审计列（creator_id / operator_id）按规格 DDL **不建外键**（跨域审计引用，避免级联耦合）。
"""


from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseCreatedMixin, BaseMixin
from app.models.dataset import Category, Image

# 规格 §10.4 annotation.geometry_json 列注释（原文较长，拼接以保证行宽）
_GEOMETRY_COMMENT = (
    "🔧 归一化坐标：box=[xc,yc,w,h] 或 polygon 顶点数组；"
    "内容大字段由 annotation JSON 文件承载，此处仅冗余常用结构"
)


class Annotation(BaseMixin, Base):
    """标注记录表（索引层，详细标注内容落 JSON）。"""

    __tablename__ = "annotation"
    __table_args__ = (
        CheckConstraint(
            "shape_type IN ('box', 'polygon', 'mask', 'track')",
            name="ck_ann_shape_type",
        ),
        CheckConstraint(
            "source IN ('manual', 'vlm_rex', 'vlm_locate', 'sam21', 'sam3', 'track', 'import')",
            name="ck_ann_source",
        ),
        CheckConstraint(
            "noise_state IN ('normal', 'noise_suspect', 'noise_filtered', 'downweighted')",
            name="ck_ann_noise_state",
        ),
        Index("idx_ann_cat", "category_id"),
        Index("idx_ann_image", "image_id"),
        Index("idx_ann_noise", "noise_state"),
        {"comment": "标注记录表（索引层，详细标注内容落 JSON）"},
    )

    image_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("image.id", name="fk_ann_image"),
        comment="图片 ID",
    )
    category_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("category.id", name="fk_ann_cat"),
        comment="类别 ID",
    )
    shape_type: Mapped[str] = mapped_column(Text, comment="矩形/多边形/Mask/跟踪轨迹")
    geometry_json: Mapped[dict] = mapped_column(
        JSONB,
        comment=_GEOMETRY_COMMENT,
    )
    confidence: Mapped[float | None] = mapped_column(Float, comment="自动标注置信度")
    source: Mapped[str] = mapped_column(
        Text,
        server_default=text("'manual'"),
        comment="来源：manual/vlm_rex/vlm_locate/sam21/sam3/track/import",
    )
    nms_applied: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("FALSE"),
        comment="是否经过 NMS",
    )
    hidden: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("FALSE"),
        comment="单框隐藏",
    )
    creator_id: Mapped[int | None] = mapped_column(BigInteger, comment="创建者用户 ID（审计列，不建外键）")
    provenance_json: Mapped[dict | None] = mapped_column(
        JSONB,
        comment="v2.0 新增：标签级血缘（来源模型版本/推理参数/ontology 版本/噪声过滤状态）",
    )
    noise_state: Mapped[str] = mapped_column(
        Text,
        server_default=text("'normal'"),
        comment="v2.0 新增：噪声感知状态（Cleanlab 标记/过滤/降权）",
    )

    image: Mapped["Image"] = relationship(lazy="selectin")
    category: Mapped["Category"] = relationship(lazy="selectin")


class AnnotationHistory(BaseCreatedMixin, Base):
    """标注留痕表（审核闭环）。"""

    __tablename__ = "annotation_history"
    __table_args__ = (
        CheckConstraint(
            "action IN ('submit', 'review_pass', 'review_reject', 'modify')",
            name="ck_ah_action",
        ),
        Index("idx_ah_image", "image_id"),
        {"comment": "标注留痕表（审核闭环）"},
    )

    image_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("image.id", name="fk_ah_image"),
        comment="图片 ID",
    )
    version: Mapped[int] = mapped_column(Integer, comment="➕ diff 版本号")
    operator_id: Mapped[int] = mapped_column(BigInteger, comment="操作者用户 ID（审计列，不建外键）")
    action: Mapped[str] = mapped_column(Text, comment="submit/review_pass/review_reject/modify")
    diff_json: Mapped[dict] = mapped_column(JSONB, comment="➕ 前后标注 diff：added/removed/modified 明细")
    reject_reason: Mapped[str | None] = mapped_column(String(512), comment="驳回原因（驳回必填）")

    image: Mapped["Image"] = relationship(lazy="selectin")
