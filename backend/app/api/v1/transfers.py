"""导入 / 导出 / 划分端点（规格 §11.3 / F-P0-06 / F-P0-07 / T03）。

导出返回二进制 ZIP（``application/zip``），不套统一 JSON 信封；
快照 ID / 指纹 / 告警数通过响应头回传，便于前端展示可追溯性：
- ``X-MarkFlow-Snapshot-Id``
- ``X-MarkFlow-Fingerprint``
- ``X-MarkFlow-Warnings``
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.core.deps import CurrentUser, DbSession, require_dataset_member
from app.core.errors import AppError, ErrorCode, ok_response
from app.models.dataset import Dataset
from app.schemas.common import ApiResponse
from app.schemas.transfer import ExportIn, ImportOut, SplitIn, SplitOut
from app.services.export_service import ExportService
from app.services.import_service import ImportService

router = APIRouter(tags=["transfer"])


def _cleanup(path: Path) -> None:
    """响应完成后清理导出临时文件。"""
    try:
        os.remove(path)
    except OSError:  # pragma: no cover - 清理失败不影响已发出的响应
        pass


@router.post(
    "/datasets/{dataset_id}/split",
    response_model=ApiResponse[SplitOut],
    summary="设置 train/val/test 划分",
)
def split_dataset(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    dto: SplitIn,
    db: DbSession,
) -> dict[str, object]:
    """按比例确定性划分并落库到 image.split（同种子可复现）。"""
    return ok_response(ExportService.split(dataset, dto.ratio, dto.seed, db))


@router.post(
    "/datasets/{dataset_id}/export",
    summary="导出标注 ZIP（YOLO / YOLO-Seg / COCO / VOC / CreateML）",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {}}, "description": "导出 ZIP"}},
)
def export_dataset(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    dto: ExportIn,
    user: CurrentUser,
    db: DbSession,
) -> FileResponse:
    """导出数据集标注；默认排除金标准样本并触发快照指纹（规格 §5.4 / F-P0-07）。"""
    zip_path, download_name, snapshot, warnings = ExportService.export(dataset, dto, user.id, db)
    headers = {"X-MarkFlow-Warnings": str(len(warnings))}
    if snapshot is not None:
        headers["X-MarkFlow-Snapshot-Id"] = str(snapshot.id)
        headers["X-MarkFlow-Fingerprint"] = snapshot.fingerprint
    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=download_name,
        headers=headers,
        background=BackgroundTask(_cleanup, zip_path),
    )


@router.post(
    "/datasets/{dataset_id}/import/annotations",
    response_model=ApiResponse[ImportOut],
    summary="导入标注（YOLO / COCO / VOC / LabelMe）",
)
async def import_annotations(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    file: Annotated[UploadFile, File(description="标注导入包（.zip）")],
    user: CurrentUser,
    db: DbSession,
    fmt: Annotated[str, Form(alias="format", description="导入格式")] = "yolo",
    import_images: Annotated[bool, Form(description="是否随包导入图片")] = True,
    create_missing_categories: Annotated[bool, Form(description="缺失类别是否自动创建")] = True,
    class_mapping: Annotated[str | None, Form(description="类别映射 JSON，如 {\"cat\":\"牛\"}")] = None,
) -> dict[str, object]:
    """导入标注与（可选）素材，登记 provenance=import。"""
    mapping: dict[str, str] | None = None
    if class_mapping:
        try:
            parsed = json.loads(class_mapping)
        except json.JSONDecodeError as exc:
            raise AppError(ErrorCode.VALIDATION_ERROR, "class_mapping 需为合法 JSON") from exc
        if not isinstance(parsed, dict) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in parsed.items()
        ):
            raise AppError(ErrorCode.VALIDATION_ERROR, "class_mapping 需为 {源类别: 目标类别} 字符串映射")
        mapping = parsed

    data = await file.read()
    return ok_response(
        ImportService.import_annotations(
            dataset,
            filename=file.filename or "import.zip",
            data=data,
            fmt=fmt,
            import_images=import_images,
            class_mapping=mapping,
            create_missing=create_missing_categories,
            user_id=user.id,
            db=db,
        )
    )
