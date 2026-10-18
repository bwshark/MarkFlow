"""开发/无 GPU 环境的确定性引擎（M2 闭环自测与演示）。

**定位**：仅在 ``INFERENCE_ENGINE=stub`` 时启用，用确定性伪检测替代真实 VLM，
使"自动标注 → 人工修正 → 审核"闭环在没有 8GB 显存与权重文件时也能端到端跑通。
生产部署必须切换为 ``rex_omni``（规格 §12.8：无 GPU 应提示用户而非静默降级）。

确定性保证：同一个文件名 → 同样的框与置信度，便于回归测试与复现。
"""

from __future__ import annotations

import hashlib
import math
import random
from pathlib import Path

from app.engine.base import Detection, MaskResult


def image_size(image_path: str) -> tuple[int, int]:
    """读取图片尺寸；失败返回 (0, 0)。"""
    try:
        from PIL import Image as PILImage

        with PILImage.open(image_path) as handle:
            return handle.size
    except Exception:  # noqa: BLE001 - 尺寸不可用由调用方处理
        return 0, 0


class StubDetectionEngine:
    """确定性伪检测：每个 ontology 条目产出一个框。"""

    name = "stub"
    version = "stub-0.1.0"

    def detect(
        self,
        image_path: str,
        ontology: dict[str, str],
        conf_threshold: float,
    ) -> list[Detection]:
        """按文件名派生随机种子，逐个 ontology 文本产出稳定框。"""
        width, height = image_size(image_path)
        if width <= 0 or height <= 0:
            return []

        seed_source = Path(image_path).name or image_path
        seed = int(hashlib.sha256(seed_source.encode("utf-8")).hexdigest()[:12], 16)
        rng = random.Random(seed)

        detections: list[Detection] = []
        for label in ontology.values():
            box_w = rng.uniform(0.18, 0.42)
            box_h = rng.uniform(0.18, 0.42)
            xc = rng.uniform(box_w / 2, 1.0 - box_w / 2)
            yc = rng.uniform(box_h / 2, 1.0 - box_h / 2)
            confidence = round(rng.uniform(0.42, 0.95), 4)
            if confidence < conf_threshold:
                continue
            x1 = (xc - box_w / 2) * width
            y1 = (yc - box_h / 2) * height
            x2 = (xc + box_w / 2) * width
            y2 = (yc + box_h / 2) * height
            detections.append(
                Detection(
                    xyxy=(round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)),
                    confidence=confidence,
                    label=label,
                )
            )
        return detections


class StubSamEngine:
    """确定性掩码精修：用框内切椭圆近似目标轮廓。"""

    name = "sam21"
    version = "stub-mask-0.1.0"
    _POINTS = 24

    def segment(
        self,
        image_path: str,
        boxes: list[tuple[float, float, float, float]],
    ) -> list[MaskResult]:
        """把每个框转为内切椭圆多边形（归一化坐标）。"""
        width, height = image_size(image_path)
        if width <= 0 or height <= 0:
            return []

        results: list[MaskResult] = []
        for x1, y1, x2, y2 in boxes:
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            rx, ry = abs(x2 - x1) / 2, abs(y2 - y1) / 2
            polygon = []
            for index in range(self._POINTS):
                angle = 2 * math.pi * index / self._POINTS
                px = min(width, max(0.0, cx + rx * math.cos(angle)))
                py = min(height, max(0.0, cy + ry * math.sin(angle)))
                polygon.append([round(px / width, 6), round(py / height, 6)])
            results.append(MaskResult(polygon=polygon, score=0.9))
        return results
