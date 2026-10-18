"""图片/素材 DTO（规格 §11.4 画布工作台左栏）。

真实文件内容落盘于 ``storage/projects/{pid}/datasets/{did}/``，
库内只存元数据；工作台通过 ``GET /images/{id}/file`` 取二进制。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ImageListItemOut(BaseModel):
    """图片列表项（含当前标注数与版本，供左栏状态徽标）。"""

    id: int
    dataset_id: int
    filename: str
    width: int
    height: int
    file_size: int
    split: str
    annotation_status: str
    annotation_version: int
    annotation_count: int
    is_golden: bool
    created_at: datetime | None = None
