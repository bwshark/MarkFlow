"""存储分层布局（规格 §10.3 / T03）。

分层结构（根目录由 settings.storage_root 决定，默认 ./storage）：
  storage/
    projects/{project_id}/datasets/{dataset_id}/   素材根（image.file_path 落盘于此）
      .markflow/snapshots/v{version}/manifest.json 数据集快照 manifest（T03）
    .uploads/{upload_id}/                           分片临时目录
    .exports/{zip_name}                             导出 ZIP 临时文件（响应后清理）
    .imports/{batch_id}/                            导入解包临时目录
    weights/...                                      模型权重（config 另管）
"""

from __future__ import annotations

import os
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode

_SETTINGS = get_settings()

_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
_VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
_LABELME_EXT = {".json", ".xml", ".zip"}

# 数据集内元数据目录名（快照/导出清单；点前缀避免与素材混淆）
_META_DIRNAME = ".markflow"


def image_exts() -> set[str]:
    """允许的图片扩展名集合（导出/导入共用）。"""
    return set(_IMAGE_EXT)


def storage_root() -> Path:
    """存储根目录（**绝对路径**，惰性创建）。

    统一返回绝对路径，避免 ``image.file_path`` 落成相对路径后，读取时
    按启动目录二次拼接导致 ``storage/storage/...`` 的路径错位。
    """
    root = Path(_SETTINGS.storage_root).expanduser()
    if not root.is_absolute():
        root = Path.cwd() / root
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def dataset_dir(project_id: int, dataset_id: int) -> Path:
    """数据集素材根目录（惰性创建）。"""
    d = storage_root() / "projects" / str(project_id) / "datasets" / str(dataset_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def upload_tmp_dir(upload_id: str) -> Path:
    """分片上传临时目录（惰性创建）。"""
    d = storage_root() / ".uploads" / upload_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def dataset_meta_dir(project_id: int, dataset_id: int) -> Path:
    """数据集元数据根（快照/导出清单，与素材分离；惰性创建）。"""
    d = dataset_dir(project_id, dataset_id) / _META_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def snapshot_dir(project_id: int, dataset_id: int, version: int) -> Path:
    """快照 manifest 目录（惰性创建）。"""
    d = dataset_meta_dir(project_id, dataset_id) / "snapshots" / f"v{version}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_tmp_dir() -> Path:
    """导出 ZIP 临时目录（惰性创建）。"""
    d = storage_root() / ".exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def import_batch_dir(batch_id: str) -> Path:
    """导入解包临时目录（惰性创建）。"""
    d = storage_root() / ".imports" / batch_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_filename(name: str) -> str:
    """剥离路径分量，拒绝路径穿越；返回纯文件名。"""
    base = os.path.basename(name)
    if base != name or base in ("", ".", ".."):
        raise AppError(ErrorCode.PATH_TRAVERSAL_BLOCKED)
    return base


def allowed_ext(filename: str, kind: str) -> str:
    """按数据集类型校验扩展名，返回小写扩展名（含点）。"""
    ext = Path(filename).suffix.lower()
    if kind == "image":
        allowed = _IMAGE_EXT
    elif kind == "video":
        allowed = _VIDEO_EXT
    else:  # labelme
        allowed = _IMAGE_EXT | _LABELME_EXT
    if ext not in allowed:
        raise AppError(ErrorCode.FILE_TYPE_NOT_ALLOWED, f"不支持的文件类型：{ext}")
    return ext
