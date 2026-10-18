"""上传/文件管理端点（规格 §11.3 / T03）。

数据集级端点按 dataset_id 反查项目并校验成员关系；提供：
- 单文件直传（小文件）
- 分片上传（init -> 逐片 PUT -> complete / abort）
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, UploadFile

from app.core.deps import DbSession, require_dataset_member
from app.core.errors import ok_response
from app.models.dataset import Dataset, Image
from app.schemas.common import ApiResponse
from app.schemas.upload import ChunkAck, ImageOut, UploadCompleteOut, UploadInitIn, UploadInitOut
from app.services.upload_service import UploadService

router = APIRouter(tags=["upload"])


def _image_out(img: Image) -> ImageOut:
    """Image 实体 -> ImageOut。"""
    return ImageOut(
        id=img.id,
        dataset_id=img.dataset_id,
        filename=img.filename,
        file_path=img.file_path,
        width=img.width,
        height=img.height,
        file_size=img.file_size,
        md5=img.md5,
        split=img.split,
        annotation_status=img.annotation_status,
        created_at=img.created_at,
    )


@router.post(
    "/datasets/{dataset_id}/files",
    response_model=ApiResponse[UploadCompleteOut],
    summary="单文件直传（小文件）",
)
async def upload_single(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    file: UploadFile,
    db: DbSession,
) -> dict[str, object]:
    """单文件直传：适用于普通图片/小文件（无需分片握手）。"""
    data = await file.read()
    image = UploadService.single_file(dataset, file.filename or "file.bin", data, db)
    return ok_response(UploadCompleteOut(image=_image_out(image)))


@router.post(
    "/datasets/{dataset_id}/upload/init",
    response_model=ApiResponse[UploadInitOut],
    summary="初始化分片上传",
)
def upload_init(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    dto: UploadInitIn,
    db: DbSession,
) -> dict[str, object]:
    """声明文件元数据，获取 upload_id 与分片规划。"""
    return ok_response(UploadService.init(dataset, dto, db))


@router.put(
    "/datasets/{dataset_id}/upload/{upload_id}/chunks/{index}",
    response_model=ApiResponse[ChunkAck],
    summary="上传分片",
    dependencies=[Depends(require_dataset_member())],
)
async def upload_chunk(
    upload_id: Annotated[str, Path(description="上传会话 ID")],
    index: Annotated[int, Path(ge=0, description="分片序号（从 0 开始）")],
    file: UploadFile,
) -> dict[str, object]:
    """上传单个分片（multipart，字段名 file）。"""
    data = await file.read()
    received = UploadService.save_chunk(upload_id, index, data)
    return ok_response(ChunkAck(upload_id=upload_id, index=index, received=received))


@router.post(
    "/datasets/{dataset_id}/upload/{upload_id}/complete",
    response_model=ApiResponse[UploadCompleteOut],
    summary="完成分片上传",
)
def upload_complete(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    upload_id: Annotated[str, Path(description="上传会话 ID")],
    db: DbSession,
) -> dict[str, object]:
    """拼接分片、校验并落库 image 记录。"""
    image = UploadService.complete(dataset, upload_id, db)
    return ok_response(UploadCompleteOut(image=_image_out(image)))


@router.post(
    "/datasets/{dataset_id}/upload/{upload_id}/abort",
    response_model=ApiResponse[None],
    summary="中止上传",
    dependencies=[Depends(require_dataset_member())],
)
def upload_abort(
    upload_id: Annotated[str, Path(description="上传会话 ID")],
    db: DbSession,
) -> dict[str, object]:
    """清理上传会话临时目录。"""
    UploadService.abort(upload_id)
    return ok_response(None)
