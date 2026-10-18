"""分片上传与会话管理（T03，规格 §11.3 / §10.3）。

会话元数据以 ``session.json`` 落盘于 ``.uploads/{upload_id}/``，分片以
``{index:06d}.part`` 落盘；complete 时按序拼接、可选 MD5 校验、落库 image 记录并
自增 dataset.file_count。会话临时目录在 complete/abort 时清理。
"""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode
from app.core.storage import allowed_ext, dataset_dir, safe_filename, upload_tmp_dir
from app.models.dataset import Dataset, Image
from app.schemas.upload import UploadInitIn, UploadInitOut
from app.utils.hashing import file_md5

_SETTINGS = get_settings()


class UploadService:
    """上传领域服务。"""

    @staticmethod
    def init(dataset: Dataset, dto: UploadInitIn, db: Session) -> UploadInitOut:
        """初始化上传会话，返回 upload_id 与分片规划。"""
        ext = allowed_ext(dto.filename, dataset.kind)
        upload_id = uuid.uuid4().hex
        tmp = upload_tmp_dir(upload_id)
        session = {
            "upload_id": upload_id,
            "dataset_id": dataset.id,
            "project_id": dataset.project_id,
            "filename": safe_filename(dto.filename),
            "ext": ext,
            "total_size": dto.total_size,
            "md5": dto.md5,
            "mime_type": dto.mime_type,
            "total_chunks": max(
                1,
                (dto.total_size + _SETTINGS.upload_chunk_size - 1) // _SETTINGS.upload_chunk_size,
            ),
        }
        (tmp / "session.json").write_text(json.dumps(session), encoding="utf-8")
        return UploadInitOut(
            upload_id=upload_id,
            total_chunks=session["total_chunks"],
            chunk_size=_SETTINGS.upload_chunk_size,
        )

    @staticmethod
    def save_chunk(upload_id: str, index: int, data: bytes) -> int:
        """落盘单个分片，返回接收字节数。"""
        tmp = upload_tmp_dir(upload_id)
        if not (tmp / "session.json").exists():
            raise AppError(ErrorCode.UPLOAD_SESSION_NOT_FOUND)
        (tmp / f"{index:06d}.part").write_bytes(data)
        return len(data)

    @staticmethod
    def complete(dataset: Dataset, upload_id: str, db: Session) -> Image:
        """拼接分片、校验、落库 image 记录。"""
        tmp = upload_tmp_dir(upload_id)
        session_file = tmp / "session.json"
        if not session_file.exists():
            raise AppError(ErrorCode.UPLOAD_SESSION_NOT_FOUND)
        session = json.loads(session_file.read_text(encoding="utf-8"))

        parts = sorted(tmp.glob("*.part"), key=lambda p: p.name)
        if len(parts) != session["total_chunks"]:
            raise AppError(
                ErrorCode.CHUNK_OR_FILE_CHECKSUM_MISMATCH,
                f"分片缺失：收到 {len(parts)}/{session['total_chunks']}",
            )

        dest_dir = dataset_dir(session["project_id"], session["dataset_id"])
        dest = dest_dir / session["filename"]
        with dest.open("wb") as out:
            for part in parts:
                out.write(part.read_bytes())

        md5 = file_md5(dest)
        if session.get("md5") and session["md5"] != md5:
            dest.unlink(missing_ok=True)
            raise AppError(ErrorCode.CHUNK_OR_FILE_CHECKSUM_MISMATCH, "整体 MD5 校验失败")

        image = UploadService._persist_image(dataset, dest, dest.stat().st_size, md5, db)
        shutil.rmtree(tmp, ignore_errors=True)
        return image

    @staticmethod
    def abort(upload_id: str) -> None:
        """中止并清理上传会话临时目录。"""
        shutil.rmtree(upload_tmp_dir(upload_id), ignore_errors=True)

    @staticmethod
    def single_file(dataset: Dataset, filename: str, data: bytes, db: Session) -> Image:
        """单文件直传（小文件便捷通道）。"""
        allowed_ext(filename, dataset.kind)
        name = safe_filename(filename)
        dest_dir = dataset_dir(dataset.project_id, dataset.id)
        dest = dest_dir / name
        dest.write_bytes(data)
        md5 = file_md5(dest)
        return UploadService._persist_image(dataset, dest, dest.stat().st_size, md5, db)

    @staticmethod
    def _persist_image(
        dataset: Dataset, dest: Path, file_size: int, md5: str, db: Session
    ) -> Image:
        """读取图片尺寸并写入 image 记录，自增 dataset.file_count。"""
        from PIL import Image as PILImage

        width, height = 0, 0
        try:
            with PILImage.open(dest) as im:
                width, height = im.size
        except Exception:
            # 非图片（如视频/labelme）或解码失败：尺寸留 0，不阻断入库
            pass

        image = Image(
            dataset_id=dataset.id,
            filename=dest.name,
            file_path=str(dest),
            width=width,
            height=height,
            file_size=file_size,
            md5=md5,
            split="none",
        )
        db.add(image)
        dataset.file_count = (dataset.file_count or 0) + 1
        if dataset.status == 1:
            dataset.status = 2
        db.commit()
        db.refresh(image)
        return image
