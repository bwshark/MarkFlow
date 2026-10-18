"""推理引擎数据契约（规格 F-P0-03 / F-P0-04 / §12.6）。

分层：``api`` → ``services`` → ``engine``，引擎层不感知数据库与 HTTP，
只负责"图片 + ontology → 检测框/掩码"，便于替换 Rex-Omni / LocateAnything / SAM2.1。

坐标约定（与 autodistill / Rex-Omni 对齐）：
- 引擎对外返回**绝对像素 xyxy**（左上、右下），直接透传；
- 落库前由服务层统一归一化为 ``[xc, yc, w, h]``（规格 §10.4 geometry_json）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(slots=True, frozen=True)
class Detection:
    """单个检测结果（绝对像素 xyxy）。"""

    xyxy: tuple[float, float, float, float]
    confidence: float
    label: str
    """ontology 文本命中值（服务层据此映射回 project.category）。"""

    def to_normalized_box(self, width: int, height: int) -> list[float] | None:
        """转为归一化中心框 ``[xc, yc, w, h]``；尺寸非法返回 None。"""
        if width <= 0 or height <= 0:
            return None
        x1, y1, x2, y2 = self.xyxy
        x1, x2 = sorted((max(0.0, x1), min(float(width), x2)))
        y1, y2 = sorted((max(0.0, y1), min(float(height), y2)))
        box_w, box_h = x2 - x1, y2 - y1
        if box_w <= 0 or box_h <= 0:
            return None
        return [
            round((x1 + x2) / 2 / width, 6),
            round((y1 + y2) / 2 / height, 6),
            round(box_w / width, 6),
            round(box_h / height, 6),
        ]


@dataclass(slots=True, frozen=True)
class MaskResult:
    """掩码精修结果：归一化多边形顶点 + 质量分。"""

    polygon: list[list[float]]
    score: float


@runtime_checkable
class DetectionEngine(Protocol):
    """开放词汇检测引擎协议。"""

    name: str
    version: str

    def detect(
        self,
        image_path: str,
        ontology: dict[str, str],
        conf_threshold: float,
    ) -> list[Detection]:
        """对单张图执行开放词汇检测。"""


@runtime_checkable
class SegmentationEngine(Protocol):
    """Mask 精修引擎协议（仅框 → 掩码，不做文本检测，F-P0-04）。"""

    name: str
    version: str

    def segment(
        self,
        image_path: str,
        boxes: list[tuple[float, float, float, float]],
    ) -> list[MaskResult]:
        """对若干框输出掩码多边形（归一化）。"""
