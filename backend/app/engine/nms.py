"""非极大值抑制（规格 F-P0-05 NMS 过滤 / F-P0-03 后处理）。

纯函数实现（numpy 向量化），不依赖 torch；坐标一律绝对像素 xyxy。
"""

from __future__ import annotations

import numpy as np

Boxes = list[tuple[float, float, float, float]]


def _as_array(boxes: Boxes) -> np.ndarray:
    """把框列表转为 ``(N, 4)`` 浮点数组。"""
    if not boxes:
        return np.zeros((0, 4), dtype=np.float64)
    return np.asarray(boxes, dtype=np.float64).reshape(-1, 4)


def iou(box: tuple[float, float, float, float], others: Boxes) -> np.ndarray:
    """单框与多个框的 IoU。"""
    array = _as_array(others)
    if array.size == 0:
        return np.zeros(0, dtype=np.float64)
    x1, y1, x2, y2 = box
    inter_w = np.clip(np.minimum(x2, array[:, 2]) - np.maximum(x1, array[:, 0]), 0.0, None)
    inter_h = np.clip(np.minimum(y2, array[:, 3]) - np.maximum(y1, array[:, 1]), 0.0, None)
    intersection = inter_w * inter_h
    area_a = max(0.0, (x2 - x1)) * max(0.0, (y2 - y1))
    area_b = np.clip(array[:, 2] - array[:, 0], 0.0, None) * np.clip(array[:, 3] - array[:, 1], 0.0, None)
    union = area_a + area_b - intersection
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(union > 0, intersection / union, 0.0)
    return result


def nms_indices(
    boxes: Boxes,
    scores: list[float],
    iou_threshold: float = 0.5,
) -> list[int]:
    """返回保留下来的索引（按置信度降序贪心抑制）。

    Args:
        boxes: 绝对像素 xyxy 列表。
        scores: 与 boxes 等长的置信度。
        iou_threshold: IoU 阈值，超过即抑制低分框。
    """
    if not boxes or len(boxes) != len(scores):
        return []
    if not 0.0 <= iou_threshold <= 1.0:
        raise ValueError("iou_threshold 需在 [0, 1] 区间")

    order = sorted(range(len(boxes)), key=lambda index: scores[index], reverse=True)
    kept: list[int] = []
    while order:
        current = order[0]
        kept.append(current)
        if len(order) == 1:
            break
        overlaps = iou(boxes[current], [boxes[index] for index in order[1:]])
        order = [index for index, overlap in zip(order[1:], overlaps, strict=True) if overlap <= iou_threshold]
    return kept
