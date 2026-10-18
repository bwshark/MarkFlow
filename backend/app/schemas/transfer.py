"""导入 / 导出 / 划分 DTO（规格 §11.3 / F-P0-06 / F-P0-07）。

- 导出：多格式 ZIP（YOLO / YOLO-Seg / COCO / VOC / CreateML），触发快照指纹；
- 导入：多格式标注（YOLO / COCO / VOC / LabelMe），登记 provenance=import；
- 划分：train/val/test 比例落到 ``image.split``（确定性，可复现）。
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ApiModel

# 导出格式（规格 F-P0-07）
ExportFormat = Literal["yolo", "yolo-seg", "coco", "voc", "createml"]
# 导入格式（规格 F-P0-06）
ImportFormat = Literal["yolo", "yolo-seg", "coco", "voc", "labelme"]

_SPLIT_RATIO_PATTERN = r"^\d+(\.\d+)?:\d+(\.\d+)?:\d+(\.\d+)?$"


class SplitIn(ApiModel):
    """设置数据集划分比例并落库（确定性分配，便于复现）。"""

    ratio: str = Field(
        default="8:1:1",
        pattern=_SPLIT_RATIO_PATTERN,
        description="train:val:test 比例，如 8:1:1",
        examples=["8:1:1"],
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        description="划分随机种子；缺省按 dataset.id 派生（同数据集多次划分结果一致）",
    )

    @field_validator("ratio")
    @classmethod
    def _check_ratio(cls, value: str) -> str:
        """比例三段式且总和为正。"""
        parts = [float(p) for p in value.split(":")]
        if sum(parts) <= 0:
            raise ValueError("split ratio 总和必须大于 0")
        return value


class SplitOut(BaseModel):
    """划分结果：各子集样本数。"""

    dataset_id: int
    ratio: str
    seed: int
    total: int
    counts: dict[str, int]


class ExportIn(ApiModel):
    """导出参数（POST body）。"""

    format: ExportFormat = Field(default="yolo", description="导出格式")
    include_images: bool = Field(default=True, description="是否把素材文件打进 ZIP")
    include_golden: bool = Field(
        default=False,
        description="是否包含金标准样本（默认排除，规格 §5.4）",
    )
    use_split: bool = Field(
        default=True,
        description="是否按 train/val/test 划分输出（关闭则全部落在 all/）",
    )
    ratio: str | None = Field(
        default=None,
        pattern=_SPLIT_RATIO_PATTERN,
        description="覆盖数据集划分比例（缺省用 dataset.split_ratio）",
    )
    image_ids: list[int] | None = Field(
        default=None,
        description="仅导出选中图片；缺省为全量",
    )
    create_snapshot: bool = Field(
        default=True,
        description="导出是否触发数据集快照指纹（规格 F-P0-07）",
    )


class ImportOut(BaseModel):
    """导入结果：计数 + 告警明细（不静默丢弃）。"""

    format: str
    batch_id: str
    created_images: int
    existing_images: int
    created_categories: int
    annotations: int
    skipped: int
    warnings: list[str]
