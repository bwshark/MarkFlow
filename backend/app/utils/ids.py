"""ID 生成与短指纹格式化（设计 §2.1）。

T02 仅落地通用骨架；upload_id / task_id 生成器随 T03 分片上传与后台任务使用。
"""

import secrets
import uuid


def new_uuid_hex() -> str:
    """生成 32 位十六进制随机 ID（uuid4）。"""
    return uuid.uuid4().hex


def new_token_value() -> str:
    """生成 URL 安全的随机令牌值（32 字节熵，用于 upload_id / task_id）。"""
    return secrets.token_urlsafe(32)


def short_fingerprint(fingerprint: str, length: int = 8) -> str:
    """短指纹格式化：取指纹前 N 位（列表展示用，详情展示全量）。

    Args:
        fingerprint: 完整指纹（如 SHA-256 十六进制）。
        length: 保留位数，默认 8。

    Returns:
        前 ``length`` 位指纹；输入为空时返回空串。
    """
    if not fingerprint:
        return ""
    return fingerprint[:length]
