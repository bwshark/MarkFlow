"""数据集域 ORM：dataset / image / category / schema_migration（规格 §10.3 / §10.4）。

- ``image`` 仅存元数据与索引，标注内容 JSON 落盘（``annotation_path`` 指向文件）；
- ``schema_migration`` 承载标签 schema 演进的业务迁移记录（规格 §6.3，与 Alembic 分层互不越界）。
"""

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseCreatedMixin, BaseMixin
from app.models.project import Project

# 数据集来源类型枚举（规格 §10.3）
KINDS: tuple[str, ...] = ("image", "video", "labelme")


class Dataset(BaseMixin, Base):
    """数据集表。"""

    __tablename__ = "dataset"
    __table_args__ = (
        CheckConstraint("kind IN ('image', 'video', 'labelme')", name="ck_dataset_kind"),
        Index("idx_ds_project", "project_id"),
        {"comment": "数据集表"},
    )

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("project.id", name="fk_ds_project"),
        comment="项目 ID",
    )
    name: Mapped[str] = mapped_column(String(128), comment="数据集名")
    kind: Mapped[str] = mapped_column(Text, comment="来源类型")
    source_path: Mapped[str] = mapped_column(String(512), comment="素材根目录")
    file_count: Mapped[int] = mapped_column(
        Integer,
        server_default=text("0"),
        comment="素材文件数",
    )
    annotation_count: Mapped[int] = mapped_column(
        Integer,
        server_default=text("0"),
        comment="标注记录数",
    )
    split_ratio: Mapped[str | None] = mapped_column(
        String(32),
        server_default=text("'8:1:1'"),
        comment="train:val:test",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger,
        server_default=text("1"),
        comment="1=构建中 2=就绪 3=异常",
    )

    project: Mapped["Project"] = relationship(lazy="selectin")
    images: Mapped[list["Image"]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
    )


class Image(BaseMixin, Base):
    """图片/帧表（素材落盘，库内仅元数据）。"""

    __tablename__ = "image"
    __table_args__ = (
        CheckConstraint(
            "split IN ('train', 'val', 'test', 'none')",
            name="ck_image_split",
        ),
        CheckConstraint(
            "annotation_status IN ('unannotated', 'pending_review', 'approved', 'rejected', 'auto_generated')",
            name="ck_image_annotation_status",
        ),
        Index("idx_img_status", "annotation_status"),
        Index("idx_img_dataset", "dataset_id"),
        Index("idx_img_golden", "is_golden"),
        {"comment": "图片/帧表"},
    )

    dataset_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("dataset.id", name="fk_img_dataset"),
        comment="数据集 ID",
    )
    filename: Mapped[str] = mapped_column(String(255), comment="文件名")
    file_path: Mapped[str] = mapped_column(String(512), comment="素材相对/绝对路径，🔧 不存文件内容")
    width: Mapped[int] = mapped_column(Integer, comment="宽（像素）")
    height: Mapped[int] = mapped_column(Integer, comment="高（像素）")
    file_size: Mapped[int] = mapped_column(
        BigInteger,
        server_default=text("0"),
        comment="文件大小（字节）",
    )
    md5: Mapped[str | None] = mapped_column(CHAR(32), comment="文件 MD5")
    split: Mapped[str] = mapped_column(
        Text,
        server_default=text("'none'"),
        comment="数据集划分",
    )
    annotation_path: Mapped[str | None] = mapped_column(
        String(512),
        comment="🔧 标注内容 JSON 落盘路径索引",
    )
    annotation_status: Mapped[str] = mapped_column(
        Text,
        server_default=text("'unannotated'"),
        comment="➕ 审核状态（auto_generated 为 AutoPipeline 自动标注专用，跳过人工审核流转）",
    )
    annotation_version: Mapped[int] = mapped_column(
        Integer,
        server_default=text("0"),
        comment="➕ 修改留痕版本号",
    )
    provenance_json: Mapped[dict | None] = mapped_column(
        JSONB,
        comment="v2.0 新增：图片级血缘（来源类型/原始路径/采集批次/采集场景等）",
    )
    is_golden: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("FALSE"),
        comment="v2.0 新增：金标准集标记，训练划分/自动标注/导出默认排除",
    )

    dataset: Mapped["Dataset"] = relationship(back_populates="images")


class Category(BaseMixin, Base):
    """类别字典表。"""

    __tablename__ = "category"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uk_cat_project_name"),
        {"comment": "类别字典表"},
    )

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("project.id", name="fk_cat_project"),
        comment="项目 ID",
    )
    name: Mapped[str] = mapped_column(String(64), comment="类别名")
    supercategory: Mapped[str | None] = mapped_column(String(64), comment="父类别")
    color: Mapped[str | None] = mapped_column(String(16), comment="画布显示色")
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("TRUE"),
        comment="是否启用",
    )

    project: Mapped["Project"] = relationship(lazy="selectin")


class SchemaMigration(BaseCreatedMixin, Base):
    """标签 schema 演进迁移记录表（v2.0 新增，规格 §6.3）。"""

    __tablename__ = "schema_migration"
    __table_args__ = ({"comment": "标签 schema 演进迁移记录表（v2.0 新增）"},)

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("project.id", name="fk_sm_project"),
        comment="项目 ID",
    )
    from_schema: Mapped[dict] = mapped_column(JSONB, comment="迁移前 schema（类别映射）")
    to_schema: Mapped[dict] = mapped_column(JSONB, comment="迁移后 schema")
    migration_map: Mapped[dict] = mapped_column(JSONB, comment="类别 from→to 映射")
    operator_id: Mapped[int] = mapped_column(BigInteger, comment="操作者用户 ID")

    project: Mapped["Project"] = relationship(lazy="selectin")
