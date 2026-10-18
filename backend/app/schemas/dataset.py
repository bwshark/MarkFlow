"""数据集 DTO（规格 §11.3 / 设计 §3.4）。

上传/导入/导出/快照 DTO 随 T03 补齐；T02 仅落地数据集 CRUD 与统计。
"""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ApiModel

# 数据集来源类型（规格 §10.3）
DatasetKind = Literal["image", "video", "labelme"]
# 数据集状态（规格 §10.3：1=构建中 2=就绪 3=异常）
DatasetStatus = Literal[1, 2, 3]

_SPLIT_RATIO_PATTERN = re.compile(r"^\d+(\.\d+)?:\d+(\.\d+)?:\d+(\.\d+)?$")


class DatasetCreate(ApiModel):
    """创建数据集。"""

    name: str = Field(min_length=1, max_length=128, description="数据集名")
    kind: DatasetKind = Field(description="来源类型")


class DatasetUpdate(ApiModel):
    """编辑数据集（名称 / 划分比例 / 状态）。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    split_ratio: str | None = Field(
        default=None,
        description="train:val:test 比例，如 8:1:1",
        examples=["8:1:1"],
    )
    status: DatasetStatus | None = Field(default=None, description="1=构建中 2=就绪 3=异常")

    @field_validator("split_ratio")
    @classmethod
    def _validate_split_ratio(cls, value: str | None) -> str | None:
        """校验划分比例格式（三段式，支持小数）。"""
        if value is not None and not _SPLIT_RATIO_PATTERN.match(value):
            raise ValueError("split_ratio 需为 train:val:test 三段式，如 8:1:1")
        return value


class CategoryCount(BaseModel):
    """类别分布项。"""

    category_id: int
    name: str
    count: int


class DatasetStats(BaseModel):
    """数据集统计（设计 §3.4：类别分布/标注数/空标注样本）。"""

    file_count: int
    annotation_count: int
    category_distribution: list[CategoryCount]
    empty_annotation_count: int


class DatasetOut(BaseModel):
    """数据集输出。"""

    id: int
    project_id: int
    name: str
    kind: str
    source_path: str
    file_count: int
    annotation_count: int
    split_ratio: str | None
    status: int
    stats: DatasetStats
    created_at: datetime
    updated_at: datetime
