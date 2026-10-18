"""Rex-Omni-3B 适配层（规格 F-P0-03 / §12.6）。

**输出契约**（模型文本输出解析，纯函数可单测）：
    模型需产出 JSON 数组，元素形如
    ``{"label": "cattle", "bbox": [x1, y1, x2, y2], "score": 0.87}``
    bbox 为**绝对像素 xyxy**（与 autodistill 一致，直接透传）；
    若四个值均 ≤ 1 则按归一化坐标自动放大到像素。

真实权重加载为惰性行为：缺 torch/transformers 或权重目录时抛
``ENGINE_UNAVAILABLE``（503），提示切换到 ``INFERENCE_ENGINE=stub`` 或安装推理依赖，
绝不静默降级（规格 §12.8）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.engine.base import Detection
from app.engine.stub import image_size

_JSON_ARRAY = re.compile(r"\[.*\]", re.DOTALL)
_LABEL_KEYS = ("label", "text", "name", "category", "class")
_BOX_KEYS = ("bbox", "box", "xyxy", "rect")


def extract_json_payload(raw: str) -> Any:
    """从模型输出文本中提取 JSON（容忍前后缀说明文字）。"""
    text = raw.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = _JSON_ARRAY.search(text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise AppError(ErrorCode.INFERENCE_FAILED, f"模型输出 JSON 解析失败：{exc}") from exc
    raise AppError(ErrorCode.INFERENCE_FAILED, "模型输出未包含可解析的 JSON")


def parse_detections(
    raw: str,
    width: int,
    height: int,
    conf_threshold: float = 0.0,
) -> list[Detection]:
    """把 Rex-Omni 文本输出解析为 :class:`Detection` 列表。"""
    payload = extract_json_payload(raw)
    if isinstance(payload, dict):
        for key in ("objects", "detections", "boxes", "results"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            payload = [payload]
    if not isinstance(payload, list):
        raise AppError(ErrorCode.INFERENCE_FAILED, "模型输出结构不符合预期")

    normalized_input = True
    raw_boxes: list[tuple[float, float, float, float, str, float]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        label = next((str(item[key]) for key in _LABEL_KEYS if item.get(key)), "")
        box = next((item[key] for key in _BOX_KEYS if isinstance(item.get(key), list | tuple)), None)
        score = item.get("score", item.get("confidence", 0.0))
        if not label or not box or len(box) != 4:
            continue
        try:
            coords = [float(value) for value in box]
            confidence = float(score)
        except (TypeError, ValueError):
            continue
        if confidence < conf_threshold:
            continue
        if max(coords) > 1.0:
            normalized_input = False
        raw_boxes.append((coords[0], coords[1], coords[2], coords[3], label, confidence))

    detections: list[Detection] = []
    for x1, y1, x2, y2, label, confidence in raw_boxes:
        if normalized_input:
            x1, x2 = x1 * width, x2 * width
            y1, y2 = y1 * height, y2 * height
        x1, x2 = sorted((max(0.0, x1), min(float(width), x2)))
        y1, y2 = sorted((max(0.0, y1), min(float(height), y2)))
        if x2 - x1 <= 0 or y2 - y1 <= 0:
            continue
        detections.append(
            Detection(
                xyxy=(round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)),
                confidence=round(confidence, 4),
                label=label,
            )
        )
    return detections


class RexOmniEngine:
    """Rex-Omni-3B 开放词汇检测引擎（主链路）。"""

    name = "rex_omni"

    def __init__(self, model_path: str, device: str, imgsz: int) -> None:
        """记录权重位置与推理参数，不立即加载模型。"""
        self.model_path = model_path
        self.device = device
        self.imgsz = imgsz
        self.version = f"rex-omni-3b@{Path(model_path).name}"
        self._model: Any = None
        self._processor: Any = None

    # ------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        """惰性加载模型（首次推理时触发）。"""
        if self._model is not None and self._processor is not None:
            return
        try:
            import torch  # noqa: F401  # 仅探测依赖是否可用
            from transformers import AutoModelForVision2Seq, AutoProcessor
        except ImportError as exc:
            raise AppError(
                ErrorCode.ENGINE_UNAVAILABLE,
                "Rex-Omni 推理依赖未安装（torch / transformers）；"
                "可安装后重试，或设置 INFERENCE_ENGINE=stub 跑通闭环",
            ) from exc

        source = self.model_path
        if not Path(source).exists() and "/" not in source:
            raise AppError(ErrorCode.ENGINE_UNAVAILABLE, f"Rex-Omni 权重不存在：{source}")

        try:
            self._processor = AutoProcessor.from_pretrained(source, trust_remote_code=True)
            self._model = AutoModelForVision2Seq.from_pretrained(
                source,
                trust_remote_code=True,
                torch_dtype="auto",
            ).to(self.device)
            self._model.eval()
        except Exception as exc:  # noqa: BLE001 - 加载失败按显存/依赖问题上报
            raise AppError(ErrorCode.MODEL_LOAD_OOM, f"Rex-Omni 加载失败：{exc}") from exc

    def _build_messages(self, image_path: str, ontology: dict[str, str]) -> list[dict[str, Any]]:
        """构造对话输入：图片 + 类别文本提示。"""
        prompts = "、".join(ontology.values())
        instruction = (
            f"检测图中以下目标：{prompts}。"
            '仅输出 JSON 数组，元素格式 {"label": 类别名, "bbox": [x1,y1,x2,y2], "score": 置信度}，'
            "bbox 为绝对像素坐标。"
        )
        return [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": image_path},
                    {"type": "text", "text": instruction},
                ],
            }
        ]

    def detect(
        self,
        image_path: str,
        ontology: dict[str, str],
        conf_threshold: float,
    ) -> list[Detection]:
        """执行单图检测，返回绝对像素 xyxy。"""
        width, height = image_size(image_path)
        if width <= 0 or height <= 0:
            raise AppError(ErrorCode.INFERENCE_FAILED, f"图片无法解码：{image_path}")
        self._ensure_loaded()

        try:
            messages = self._build_messages(image_path, ontology)
            inputs = self._processor.apply_chat_template(
                messages,
                add_generation_prompt=True,
                return_tensors="pt",
            ).to(self.device)
            generated = self._model.generate(**inputs, max_new_tokens=1024, do_sample=False)
            prompt_len = inputs["input_ids"].shape[1]
            text = self._processor.batch_decode(
                generated[:, prompt_len:],
                skip_special_tokens=True,
            )[0]
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - 推理异常统一上报
            raise AppError(ErrorCode.INFERENCE_FAILED, f"Rex-Omni 推理失败：{exc}") from exc

        return parse_detections(text, width, height, conf_threshold)


class LocateAnythingEngine(RexOmniEngine):
    """LocateAnything-3B 备用链路（接口与 Rex-Omni 一致）。"""

    name = "locate_anything"

    def __init__(self, model_path: str, device: str, imgsz: int) -> None:
        super().__init__(model_path, device, imgsz)
        self.version = f"locate-anything-3b@{Path(model_path).name}"
