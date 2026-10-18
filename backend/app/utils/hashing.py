"""文件/字节流摘要：SHA-256 与 MD5（设计 §2.1）。

用途：refresh token 哈希（sha256）、素材完整性（md5）、快照指纹（sha256，T03）。
"""

import hashlib
from pathlib import Path

_CHUNK_SIZE = 1024 * 1024


def sha256_hex(data: bytes | str) -> str:
    """字节流/字符串的 SHA-256 十六进制摘要。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def md5_hex(data: bytes | str) -> str:
    """字节流/字符串的 MD5 十六进制摘要。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.md5(data).hexdigest()  # noqa: S324 - 素材完整性校验用途，非安全场景


def file_sha256(path: str | Path) -> str:
    """文件 SHA-256 十六进制摘要（分块读取，支持大文件）。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_md5(path: str | Path) -> str:
    """文件 MD5 十六进制摘要（分块读取，支持大文件）。"""
    digest = hashlib.md5()  # noqa: S324 - 素材完整性校验用途，非安全场景
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()
