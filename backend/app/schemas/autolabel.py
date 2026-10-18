"""自动标注 / 掩码精修 DTO（规格 §11.4 / F-P0-03 / F-P0-04）。"""

from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import ApiModel


class AutoAnnotateIn(ApiModel):
    """VLM 批量自动标注参数。"""

    engine: str | None = Field(
        default=None,
        description="检测引擎：rex_omni（主）/ locate_anything（备）/ stub（开发）；缺省取配置",
    )
    ontology: dict[str, str] | None = Field(
        default=None,
        description="类别名 → 文本提示；缺省用项目全部启用类别（名即提示）",
    )
    conf_threshold: float = Field(default=0.25, ge=0.0, le=1.0, description="置信度阈值")
    iou_threshold: float = Field(default=0.5, ge=0.0, le=1.0, description="NMS IoU 阈值")
    apply_nms: bool = Field(default=True, description="是否对检测结果做 NMS")
    overwrite: bool = Field(default=False, description="覆盖图片既有标注（默认跳过已标注图片）")
    include_golden: bool = Field(default=False, description="是否包含金标准样本（默认排除）")
    max_images: int | None = Field(default=None, ge=1, le=2000, description="本次最多处理图片数")
    dry_run: bool = Field(
        default=False,
        description="预跑模式：只检测并统计，不写标注、不改图片状态（用于校准耗时与框数预估）",
    )


class AutoPreviewItem(BaseModel):
    """预跑单图结果（仅 dry_run 返回，供前端抽样缩略图与分布核对）。"""

    image_id: int
    filename: str
    boxes: int
    avg_confidence: float | None


class AutoAnnotateOut(BaseModel):
    """自动标注结果摘要。"""

    dataset_id: int
    engine: str
    engine_version: str
    engine_mode: str
    images_total: int
    images_processed: int
    images_skipped: int
    annotations_created: int
    annotations_removed: int
    elapsed_ms: int
    dry_run: bool = False
    preview: list[AutoPreviewItem] = Field(default_factory=list)
    errors: list[str]


class SamMaskIn(ApiModel):
    """SAM2.1 掩码精修参数。"""

    image_id: int = Field(description="目标图片 ID")
    annotation_ids: list[int] | None = Field(
        default=None,
        description="待精修的标注 ID；缺省为图片内全部矩形框",
    )
    boxes: list[list[float]] | None = Field(
        default=None,
        description="额外框（归一化 [xc,yc,w,h]），用于尚未落库的框精修",
    )

    @field_validator("boxes")
    @classmethod
    def _check_boxes(cls, value: list[list[float]] | None) -> list[list[float]] | None:
        """框必须为归一化四元组。"""
        if value is None:
            return None
        for box in value:
            if len(box) != 4:
                raise ValueError("boxes 每项需为 [xc,yc,w,h]")
            if not all(0.0 <= float(item) <= 1.0 for item in box):
                raise ValueError("boxes 坐标需归一化到 [0,1]")
        return value

    @model_validator(mode="after")
    def _check_targets(self) -> "SamMaskIn":
        """至少提供一个精修目标。"""
        if not self.annotation_ids and not self.boxes:
            raise ValueError("annotation_ids 与 boxes 至少提供其一")
        return self


class SamMaskOut(BaseModel):
    """掩码精修结果。"""

    image_id: int
    refined: int
    extra_refined: int
    skipped: int
    polygons: list[dict[str, Any]]
