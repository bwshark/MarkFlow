"""数据集快照域 ORM：dataset_snapshot（规格 §10.9）。

数据集不可变快照：整体 SHA-256 指纹 + 文件级指纹清单 + manifest 落盘路径；
训练/导出绑定快照以保证可复现（规格 §6.2 / F-P0-07）。
"""


from sqlalchemy import (
    CHAR,
    BigInteger,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseCreatedMixin
from app.models.dataset import Dataset


class DatasetSnapshot(BaseCreatedMixin, Base):
    """数据集不可变快照表（v2.0 新增，训练/导出绑定）。"""

    __tablename__ = "dataset_snapshot"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version", name="uk_snap_dataset_ver"),
        {"comment": "数据集不可变快照表（v2.0 新增，训练/导出绑定）"},
    )

    dataset_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("dataset.id", name="fk_snap_dataset"),
        comment="数据集 ID",
    )
    version: Mapped[int] = mapped_column(Integer, comment="快照版本号（自增）")
    fingerprint: Mapped[str] = mapped_column(
        CHAR(64),
        comment="整体 SHA-256 指纹（标注 JSON + 素材清单）",
    )
    file_fingerprints_json: Mapped[dict] = mapped_column(JSONB, comment="文件级指纹清单")
    schema_version: Mapped[int] = mapped_column(
        Integer,
        server_default=text("1"),
        comment="标签 schema 版本（schema 演进）",
    )
    manifest_path: Mapped[str] = mapped_column(String(512), comment="快照 manifest 文件路径（含划分/统计）")
    created_by: Mapped[int] = mapped_column(BigInteger, comment="创建者用户 ID（审计列，不建外键）")

    dataset: Mapped["Dataset"] = relationship(lazy="selectin")
