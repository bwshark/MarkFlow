"""推理引擎层单元测试（NMS / Rex-Omni 输出解析 / 模型池）。"""

from __future__ import annotations

import pytest

from app.core.errors import AppError, ErrorCode
from app.engine import model_pool
from app.engine.base import Detection
from app.engine.nms import nms_indices
from app.engine.rex_omni import parse_detections
from app.engine.stub import StubDetectionEngine


def test_nms_keeps_highest_score() -> None:
    """重叠框按置信度保留高分者。"""
    boxes = [(0, 0, 100, 100), (5, 5, 105, 105), (200, 200, 260, 260)]
    kept = nms_indices(boxes, [0.9, 0.5, 0.8], 0.5)
    assert kept == [0, 2]


def test_nms_edge_cases() -> None:
    """空输入与长度不匹配安全返回。"""
    assert nms_indices([], [], 0.5) == []
    assert nms_indices([(0, 0, 1, 1)], [0.5, 0.6], 0.5) == []
    with pytest.raises(ValueError):
        nms_indices([(0, 0, 1, 1)], [0.5], 1.5)


def test_parse_detections_absolute_xyxy() -> None:
    """绝对像素 xyxy 直接透传。"""
    raw = '[{"label": "cattle", "bbox": [10, 20, 110, 90], "score": 0.88}]'
    result = parse_detections(raw, 200, 120)
    assert len(result) == 1
    assert result[0].xyxy == (10.0, 20.0, 110.0, 90.0)
    assert result[0].confidence == 0.88
    assert result[0].to_normalized_box(200, 120) == [0.3, 0.458333, 0.5, 0.583333]


def test_parse_detections_normalized_and_threshold() -> None:
    """归一化坐标自动放大，并按阈值过滤。"""
    raw = '```json\n[{"name": "cattle", "box": [0.1, 0.1, 0.5, 0.5], "confidence": 0.3}]\n```'
    result = parse_detections(raw, 100, 100, conf_threshold=0.25)
    assert result[0].xyxy == (10.0, 10.0, 50.0, 50.0)
    assert parse_detections(raw, 100, 100, conf_threshold=0.5) == []


def test_parse_detections_invalid_output_raises() -> None:
    """模型输出无 JSON：INFERENCE_FAILED。"""
    with pytest.raises(AppError) as exc:
        parse_detections("no json here", 10, 10)
    assert exc.value.code == ErrorCode.INFERENCE_FAILED


def test_stub_engine_is_deterministic(tmp_path) -> None:
    """同一文件名 → 同一组框（回归可复现）。"""
    from PIL import Image as PILImage

    image_path = tmp_path / "cow.png"
    PILImage.new("RGB", (120, 90), (10, 20, 30)).save(image_path)

    engine = StubDetectionEngine()
    ontology = {"cattle": "cattle", "feeder": "feeder"}
    first = engine.detect(str(image_path), ontology, 0.0)
    second = engine.detect(str(image_path), ontology, 0.0)
    assert [item.xyxy for item in first] == [item.xyxy for item in second]
    assert {item.label for item in first} == {"cattle", "feeder"}


def test_detection_box_guard() -> None:
    """零尺寸图返回 None，不产生非法框。"""
    detection = Detection(xyxy=(0, 0, 10, 10), confidence=0.9, label="cattle")
    assert detection.to_normalized_box(0, 0) is None


def test_model_pool_alias_and_unknown() -> None:
    """引擎别名归一化；未知引擎报 ENGINE_UNAVAILABLE。"""
    assert model_pool.normalize_engine_key("rex-omni") == "rex_omni"
    assert model_pool.normalize_engine_key("dev") == "stub"
    with pytest.raises(AppError) as exc:
        model_pool.normalize_engine_key("yolo_magic")
    assert exc.value.code == ErrorCode.ENGINE_UNAVAILABLE


def test_model_pool_reuses_instance() -> None:
    """模型池复用同一引擎实例并记录状态。"""
    model_pool.reset()
    first = model_pool.get_detection_engine("stub")
    second = model_pool.get_detection_engine("stub")
    assert first is second
    assert any(item["engine"] == "stub" for item in model_pool.status())
    assert model_pool.unload("stub")
    model_pool.reset()
