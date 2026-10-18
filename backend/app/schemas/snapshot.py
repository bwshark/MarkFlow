"""数据集快照 DTO（规格 §6.2 / §10.9 / §11.3）。

快照 = 文件级 SHA-256 + 整体 SHA-256 指纹 + manifest 落盘，绑定训练/导出的可复现基线。
"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel


class SnapshotCreateIn(ApiModel):
    """创建快照（备注可选，用于审计说明）。"""

    note: str | None = Field(default=None, max_length=512, description="快照备注（审计用）")


class SnapshotOut(BaseModel):
    """快照摘要输出。"""

    id: int
    dataset_id: int
    version: int
    fingerprint: str
    schema_version: int
    manifest_path: str
    created_by: int
    created_at: datetime


class SnapshotDetailOut(SnapshotOut):
    """快照详情：附带 manifest 全文（文件清单 / 类别 / 统计）。"""

    manifest: dict


class SnapshotFileEntry(BaseModel):
    """manifest 中的单文件条目（详情接口解析后的结构化视图，便于前端渲染）。"""

    filename: str
    split: str
    file_size: int
    width: int
    height: int
    is_golden: bool
    file_sha256: str | None
    annotation_sha256: str | None
