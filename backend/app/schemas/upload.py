"""上传/文件管理 DTO（规格 §11.3 / T03）。

分片上传会话：init -> 逐片 PUT -> complete；另提供单文件直传（小文件便捷通道）。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel


class UploadInitIn(ApiModel):
    """初始化分片上传（客户端先声明文件元数据）。"""

    filename: str = Field(min_length=1, max_length=255, description="文件名")
    total_size: int = Field(ge=1, description="文件总字节数")
    mime_type: str | None = Field(default=None, max_length=128, description="MIME 类型")
    md5: str | None = Field(
        default=None,
        pattern=r"^[0-9a-fA-F]{32}$",
        description="可选整体 MD5，complete 时校验完整性",
    )


class UploadInitOut(BaseModel):
    """初始化响应：上传会话 ID 与分片规划。"""

    upload_id: str
    total_chunks: int
    chunk_size: int


class ChunkAck(BaseModel):
    """分片接收确认。"""

    upload_id: str
    index: int
    received: int


class ImageOut(BaseModel):
    """图片/帧输出（image 表元数据）。"""

    id: int
    dataset_id: int
    filename: str
    file_path: str
    width: int
    height: int
    file_size: int
    md5: str | None
    split: str
    annotation_status: str
    created_at: datetime


class UploadCompleteOut(BaseModel):
    """完成上传响应。"""

    image: ImageOut
