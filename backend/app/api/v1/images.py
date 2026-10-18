"""图片素材端点（规格 §11.4 / 画布工作台）。

- ``GET /datasets/{id}/files``：左栏图片列表（分页 / 状态过滤 / 文件名搜索）
- ``GET /images/{id}``：单图元信息（深链直达时使用）
- ``GET /images/{id}/file``：素材二进制（画布背景图，前端带 Bearer 取 blob）
"""

from __future__ import annotations

import mimetypes
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import FileResponse

from app.core.deps import DbSession, require_dataset_member, require_image_member
from app.core.errors import ok_response
from app.models.dataset import Image
from app.schemas.common import ApiResponse, Page, PageParams
from app.schemas.image import ImageListItemOut
from app.services.image_service import ImageService

router = APIRouter(tags=["images"])


@router.get(
    "/datasets/{dataset_id}/files",
    response_model=ApiResponse[Page[ImageListItemOut]],
    summary="数据集图片列表（工作台左栏）",
    dependencies=[Depends(require_dataset_member())],
)
def list_files(
    dataset_id: Annotated[int, Path(description="数据集 ID")],
    params: Annotated[PageParams, Depends()],
    db: DbSession,
    status: Annotated[
        str | None,
        Query(
            description="按标注状态过滤，逗号分隔："
            "unannotated/pending_review/approved/rejected/auto_generated"
        ),
    ] = None,
    keyword: Annotated[str | None, Query(max_length=128, description="文件名模糊搜索")] = None,
) -> dict[str, object]:
    """图片列表（含标注数与版本，供状态徽标）。"""
    return ok_response(ImageService.list_for_dataset(dataset_id, params, db, status, keyword))


@router.get(
    "/images/{image_id}",
    response_model=ApiResponse[ImageListItemOut],
    summary="单图元信息",
)
def get_image(
    image: Annotated[Image, Depends(require_image_member())],
    db: DbSession,
) -> dict[str, object]:
    """单图元信息（深链直达 / 刷新时定位当前图）。"""
    return ok_response(ImageService.detail(image, db))


@router.get(
    "/images/{image_id}/file",
    summary="图片二进制（画布背景）",
    response_class=FileResponse,
)
def get_image_file(image: Annotated[Image, Depends(require_image_member())]) -> FileResponse:
    """返回素材原始文件；带 ETag（md5）供浏览器缓存复用。"""
    path = ImageService.resolve_file(image)
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    headers = {"Cache-Control": "private, max-age=86400"}
    if image.md5:
        headers["ETag"] = f'"{image.md5}"'
    return FileResponse(path, media_type=media_type, headers=headers)


__all__ = ["router"]
