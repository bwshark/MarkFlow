"""推理引擎层（规格 §2.6 ``core/`` 与 ``inference/`` 分层）。

- :mod:`app.engine.base`：数据契约（绝对像素 xyxy → 归一化落库）；
- :mod:`app.engine.rex_omni`：Rex-Omni / LocateAnything 检测适配（输出解析纯函数）；
- :mod:`app.engine.sam_adapter`：SAM2.1 框 → Mask 精修；
- :mod:`app.engine.stub`：无 GPU 环境的确定性引擎（仅开发/自测）；
- :mod:`app.engine.model_pool`：模型池（惰性加载 / 复用 / 闲置卸载）；
- :mod:`app.engine.nms`：NMS 后处理。
"""

from app.engine.base import Detection, DetectionEngine, MaskResult, SegmentationEngine
from app.engine.model_pool import (
    get_detection_engine,
    get_segmentation_engine,
    normalize_engine_key,
    status,
    unload,
    unload_idle,
)
from app.engine.nms import nms_indices

__all__ = [
    "Detection",
    "DetectionEngine",
    "MaskResult",
    "SegmentationEngine",
    "get_detection_engine",
    "get_segmentation_engine",
    "nms_indices",
    "normalize_engine_key",
    "status",
    "unload",
    "unload_idle",
]
