"""模型池（规格 §12.4 会话级模型池，首版退化为全局单实例）。

职责：引擎句柄的惰性构建、复用、闲置卸载与状态查询。
首版单机单用户场景按配置 ``MODEL_POOL_MODE=global`` 运行；多租户扩展时按会话键隔离。
"""

from __future__ import annotations

import time
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode
from app.engine.base import DetectionEngine, SegmentationEngine
from app.engine.rex_omni import LocateAnythingEngine, RexOmniEngine
from app.engine.sam_adapter import Sam21Engine
from app.engine.stub import StubDetectionEngine, StubSamEngine

_DETECTION: dict[str, DetectionEngine] = {}
_SEGMENTATION: dict[str, SegmentationEngine] = {}
_LAST_USED: dict[str, float] = {}

_ALIASES = {
    "stub": "stub",
    "dev": "stub",
    "rex_omni": "rex_omni",
    "rex-omni": "rex_omni",
    "locate_anything": "locate_anything",
    "locate-anything": "locate_anything",
}


def normalize_engine_key(value: str | None) -> str:
    """归一化引擎别名；未知引擎直接报错（不静默降级）。"""
    key = (value or get_settings().inference_engine or "stub").strip().lower()
    normalized = _ALIASES.get(key)
    if normalized is None:
        raise AppError(ErrorCode.ENGINE_UNAVAILABLE, f"未知推理引擎：{value}")
    return normalized


def _build_detection(key: str) -> DetectionEngine:
    """按引擎键构建检测引擎实例。"""
    settings = get_settings()
    if key == "stub":
        return StubDetectionEngine()
    if key == "rex_omni":
        return RexOmniEngine(settings.rex_omni_model_path, settings.inference_device, settings.inference_imgsz)
    return LocateAnythingEngine(
        settings.rex_omni_model_path,
        settings.inference_device,
        settings.inference_imgsz,
    )


def _build_segmentation(key: str) -> SegmentationEngine:
    """按引擎键构建分割引擎实例（stub 模式用椭圆近似）。"""
    settings = get_settings()
    if key == "stub":
        return StubSamEngine()
    return Sam21Engine(settings.sam21_model_path, settings.inference_device)


def get_detection_engine(key: str | None = None) -> DetectionEngine:
    """取检测引擎（惰性构建 + 复用）。"""
    normalized = normalize_engine_key(key)
    engine = _DETECTION.get(normalized)
    if engine is None:
        engine = _build_detection(normalized)
        _DETECTION[normalized] = engine
    _LAST_USED[f"det:{normalized}"] = time.monotonic()
    return engine


def get_segmentation_engine(key: str | None = None) -> SegmentationEngine:
    """取分割引擎（惰性构建 + 复用）。"""
    normalized = normalize_engine_key(key)
    engine = _SEGMENTATION.get(normalized)
    if engine is None:
        engine = _build_segmentation(normalized)
        _SEGMENTATION[normalized] = engine
    _LAST_USED[f"seg:{normalized}"] = time.monotonic()
    return engine


def unload(key: str | None = None) -> list[str]:
    """卸载指定引擎（缺省卸载全部），返回被卸载的键。"""
    targets = [normalize_engine_key(key)] if key else list({*_DETECTION, *_SEGMENTATION})
    removed: list[str] = []
    for item in targets:
        if _DETECTION.pop(item, None) is not None:
            removed.append(f"det:{item}")
        if _SEGMENTATION.pop(item, None) is not None:
            removed.append(f"seg:{item}")
        _LAST_USED.pop(f"det:{item}", None)
        _LAST_USED.pop(f"seg:{item}", None)
    return removed


def unload_idle(idle_seconds: int | None = None) -> list[str]:
    """卸载空闲超阈值的引擎（规格 §12.4 闲置卸载）。"""
    threshold = idle_seconds if idle_seconds is not None else get_settings().model_idle_unload_seconds
    now = time.monotonic()
    removed: list[str] = []
    for cache_key, stamp in list(_LAST_USED.items()):
        if now - stamp < threshold:
            continue
        kind, _, engine_key = cache_key.partition(":")
        store = _DETECTION if kind == "det" else _SEGMENTATION
        if store.pop(engine_key, None) is not None:
            removed.append(cache_key)
        _LAST_USED.pop(cache_key, None)
    return removed


def status() -> list[dict[str, Any]]:
    """模型池状态快照（供 SSE / 调试面板）。"""
    now = time.monotonic()
    items: list[dict[str, Any]] = []
    for kind, store in (("detection", _DETECTION), ("segmentation", _SEGMENTATION)):
        for key, engine in store.items():
            stamp = _LAST_USED.get(f"{'det' if kind == 'detection' else 'seg'}:{key}", now)
            items.append(
                {
                    "kind": kind,
                    "engine": key,
                    "version": getattr(engine, "version", "unknown"),
                    "idle_seconds": round(now - stamp, 1),
                }
            )
    return items


def reset() -> None:
    """清空模型池（测试与显存回收用）。"""
    _DETECTION.clear()
    _SEGMENTATION.clear()
    _LAST_USED.clear()
