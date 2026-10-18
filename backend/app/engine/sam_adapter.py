"""SAM2.1 掩码精修适配（规格 F-P0-04）。

职责边界：**只做框 → Mask**，不承担文本检测（文本检测统一走 Rex-Omni / SAM3）。
真实 SAM2.1 依赖 ``sam2`` 与 ``torch``，同样惰性加载；缺失时抛 ``ENGINE_UNAVAILABLE``。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.engine.base import MaskResult
from app.engine.stub import image_size


class Sam21Engine:
    """SAM2.1 分割精修引擎。"""

    name = "sam21"

    def __init__(self, model_path: str, device: str) -> None:
        """记录权重与设备，惰性加载。"""
        self.model_path = model_path
        self.device = device
        self.version = f"sam2.1@{Path(model_path).name}"
        self._predictor: Any = None

    def _ensure_loaded(self) -> None:
        """惰性构建 SAM2 predictor。"""
        if self._predictor is not None:
            return
        try:
            from sam2.build_sam import build_sam2
            from sam2.sam2_image_predictor import SAM2ImagePredictor
        except ImportError as exc:
            raise AppError(
                ErrorCode.ENGINE_UNAVAILABLE,
                "SAM2.1 推理依赖未安装（sam2 / torch）；"
                "可安装后重试，或设置 INFERENCE_ENGINE=stub 使用椭圆近似掩码",
            ) from exc
        if not Path(self.model_path).exists():
            raise AppError(ErrorCode.ENGINE_UNAVAILABLE, f"SAM2.1 权重不存在：{self.model_path}")

        try:
            model = build_sam2(str(self.model_path), device=self.device)
            self._predictor = SAM2ImagePredictor(model)
        except Exception as exc:  # noqa: BLE001 - 加载失败按显存/依赖问题上报
            raise AppError(ErrorCode.MODEL_LOAD_OOM, f"SAM2.1 加载失败：{exc}") from exc

    def segment(
        self,
        image_path: str,
        boxes: list[tuple[float, float, float, float]],
    ) -> list[MaskResult]:
        """按框生成掩码，返回归一化多边形顶点。"""
        width, height = image_size(image_path)
        if width <= 0 or height <= 0:
            raise AppError(ErrorCode.INFERENCE_FAILED, f"图片无法解码：{image_path}")
        if not boxes:
            return []
        self._ensure_loaded()

        try:
            import numpy as np
            from PIL import Image as PILImage

            with PILImage.open(image_path) as handle:
                rgb = np.asarray(handle.convert("RGB"))
            self._predictor.set_image(rgb)
            results: list[MaskResult] = []
            for box in boxes:
                masks, scores, _ = self._predictor.predict(
                    box=np.asarray(box, dtype=np.float32),
                    multimask_output=False,
                )
                polygon = _mask_to_polygon(masks[0], width, height)
                if polygon:
                    results.append(MaskResult(polygon=polygon, score=float(scores[0])))
            return results
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - 推理异常统一上报
            raise AppError(ErrorCode.INFERENCE_FAILED, f"SAM2.1 推理失败：{exc}") from exc


def _mask_to_polygon(mask: Any, width: int, height: int) -> list[list[float]]:
    """二值掩码 → 外轮廓归一化多边形（轮廓点抽稀到 ≤ 200 点）。"""
    import numpy as np

    binary = np.asarray(mask).astype(np.uint8)
    # 行/列方向投影出外接轮廓的近似：优先用 OpenCV，缺失时退化为外接框
    try:
        import cv2

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return []
        contour = max(contours, key=cv2.contourArea)
        if len(contour) > 200:
            epsilon = 0.002 * cv2.arcLength(contour, True)
            contour = cv2.approxPolyDP(contour, epsilon, True)
        points = contour.reshape(-1, 2)
    except ImportError:
        rows = np.flatnonzero(binary.any(axis=1))
        cols = np.flatnonzero(binary.any(axis=0))
        if rows.size == 0 or cols.size == 0:
            return []
        y1, y2 = int(rows[0]), int(rows[-1])
        x1, x2 = int(cols[0]), int(cols[-1])
        points = np.asarray([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])

    return [
        [round(min(1.0, max(0.0, float(x) / width)), 6), round(min(1.0, max(0.0, float(y) / height)), 6)]
        for x, y in points
    ]
