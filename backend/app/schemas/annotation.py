"""标注与审核 DTO（规格 §11.4 / F-P0-05 / F-P0-11 / F-P0-14）。

几何约定：``box=[xc, yc, w, h]``（归一化），``polygon=[[x, y], ...]``（归一化顶点）。
画布保存为**全量替换**语义：未出现在请求中的既有标注视为删除（记入 removed diff）。
"""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import ApiModel

ShapeType = Literal["box", "polygon", "mask", "track"]
AnnotationSource = Literal["manual", "vlm_rex", "vlm_locate", "sam21", "sam3", "track", "import"]
ImageStatus = Literal["unannotated", "pending_review", "approved", "rejected", "auto_generated"]
ReviewAction = Literal["pass", "reject"]


class AnnotationIn(ApiModel):
    """单条标注（画布提交项）。"""

    id: int | None = Field(default=None, description="已有标注 ID；新建留空")
    category_id: int = Field(description="类别 ID")
    shape_type: ShapeType = Field(default="box", description="矩形/多边形/Mask/轨迹")
    geometry: list[Any] = Field(description="[xc,yc,w,h] 或 [[x,y],...]（归一化）")
    confidence: float | None = Field(default=None, ge=0, le=1, description="自动标注置信度")
    hidden: bool = Field(default=False, description="单框隐藏")

    @field_validator("geometry")
    @classmethod
    def _validate_geometry(cls, value: list[Any]) -> list[Any]:
        """几何合法性：框为 4 个 [0,1] 数值，多边形为 ≥3 个顶点。"""
        if not isinstance(value, list) or not value:
            raise ValueError("geometry 不能为空")
        if len(value) == 4 and all(isinstance(item, int | float) for item in value):
            numbers = [float(item) for item in value]
            if not all(0.0 <= item <= 1.0 for item in numbers):
                raise ValueError("box 坐标需归一化到 [0,1]")
            if numbers[2] <= 0 or numbers[3] <= 0:
                raise ValueError("box 宽高需大于 0")
            return [round(item, 6) for item in numbers]
        if len(value) >= 3 and all(
            isinstance(point, list | tuple) and len(point) == 2 for point in value
        ):
            points = []
            for point in value:
                x, y = float(point[0]), float(point[1])
                if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                    raise ValueError("多边形顶点需归一化到 [0,1]")
                points.append([round(x, 6), round(y, 6)])
            return points
        raise ValueError("geometry 需为 [xc,yc,w,h] 或 ≥3 个归一化顶点")

    @model_validator(mode="after")
    def _check_shape(self) -> "AnnotationIn":
        """shape_type 与几何维度一致。"""
        is_box = len(self.geometry) == 4 and all(isinstance(item, float) for item in self.geometry)
        if self.shape_type == "box" and not is_box:
            raise ValueError("shape_type=box 时 geometry 需为 [xc,yc,w,h]")
        if self.shape_type == "polygon" and is_box:
            raise ValueError("shape_type=polygon 时 geometry 需为顶点数组")
        return self


class AnnotationSaveIn(ApiModel):
    """保存标注（全量替换 + 留痕）。"""

    annotations: list[AnnotationIn] = Field(default_factory=list, description="图片当前全部标注")
    comment: str | None = Field(default=None, max_length=512, description="修改说明（可选）")


class AnnotationOut(BaseModel):
    """标注输出。"""

    id: int
    image_id: int
    category_id: int
    category_name: str
    shape_type: str
    geometry: list[Any]
    confidence: float | None
    source: str
    hidden: bool
    noise_state: str
    provenance: dict[str, Any] | None = None


class ImageMetaOut(BaseModel):
    """标注工作台所需的图片元信息。"""

    id: int
    dataset_id: int
    filename: str
    width: int
    height: int
    split: str
    annotation_status: str
    annotation_version: int
    is_golden: bool


class HistoryOut(BaseModel):
    """留痕记录。"""

    id: int
    version: int
    action: str
    operator_id: int
    reject_reason: str | None
    diff: dict[str, Any]
    created_at: Any


class AnnotationBundleOut(BaseModel):
    """单图标注包（画布一次性加载）。"""

    image: ImageMetaOut
    annotations: list[AnnotationOut]
    history: list[HistoryOut]


class ImageStatusOut(BaseModel):
    """状态流转结果。"""

    image_id: int
    annotation_status: str
    annotation_version: int
    annotation_count: int


class NmsIn(ApiModel):
    """NMS 过滤参数。"""

    iou_threshold: float = Field(default=0.5, ge=0.0, le=1.0, description="IoU 阈值")
    category_aware: bool = Field(default=True, description="仅同类间抑制（推荐）")


class NmsOut(BaseModel):
    """NMS 结果。"""

    image_id: int
    kept: int
    removed: int
    removed_ids: list[int]


class ReviewIn(ApiModel):
    """审核动作（驳回原因由服务层校验，错误码 REJECT_REASON_REQUIRED）。"""

    action: ReviewAction = Field(description="pass=通过 / reject=驳回")
    reason: str | None = Field(default=None, max_length=512, description="驳回原因（驳回必填）")


class DiffOut(BaseModel):
    """版本 diff：新增 / 删除 / 修改。"""

    image_id: int
    from_version: int
    to_version: int
    added: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    modified: list[dict[str, Any]]


class ReviewQueueItem(BaseModel):
    """待审核队列项。"""

    image_id: int
    filename: str
    dataset_id: int
    dataset_name: str
    annotation_count: int
    annotation_version: int
    updated_at: Any


class AnnotationProvenanceItem(BaseModel):
    """标签级血缘。"""

    annotation_id: int
    source: str
    confidence: float | None
    noise_state: str
    provenance: dict[str, Any] | None


class ProvenanceOut(BaseModel):
    """图片 + 标签血缘聚合（F-P0-14）。"""

    image_id: int
    filename: str
    image_provenance: dict[str, Any] | None
    annotations: list[AnnotationProvenanceItem]
    history_count: int
