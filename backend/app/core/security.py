"""JWT 签发与校验、bcrypt 密码哈希（设计 §2.1 / 规格 §11.1）。

双令牌策略（设计 §3.4）：access 30min + refresh 7d；refresh 落 ``refresh_token``
表（sha256 存哈希）可吊销，登出即吊销。bcrypt 直接调用（免 passlib 版本噪音）。
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"

# bcrypt 算法上限 72 字节（超出部分被静默截断，显式拒绝以避免口令歧义）
_BCRYPT_MAX_BYTES = 72

_settings = get_settings()


def hash_password(password: str) -> str:
    """生成 bcrypt 密码哈希。

    Args:
        password: 明文口令（UTF-8 编码后不得超过 72 字节）。

    Returns:
        bcrypt 哈希字符串。

    Raises:
        AppError: 口令超过 bcrypt 72 字节上限（code=9004）。
    """
    if len(password.encode("utf-8")) > _BCRYPT_MAX_BYTES:
        raise AppError(ErrorCode.VALIDATION_ERROR, "密码长度超过 72 字节上限")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """校验明文口令与 bcrypt 哈希是否匹配。"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        # 哈希格式非法（历史脏数据等）按校验失败处理
        return False


def _create_token(user_id: int, token_type: str, expires_delta: timedelta) -> str:
    """签发 JWT（payload：sub=user_id / type / iat / exp）。"""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    return jwt.encode(payload, _settings.jwt_secret_key, algorithm=_settings.jwt_algorithm)


def create_access_token(user_id: int) -> str:
    """签发 access 令牌（有效期 ``ACCESS_TOKEN_EXPIRE_MINUTES``）。"""
    return _create_token(
        user_id,
        TOKEN_TYPE_ACCESS,
        timedelta(minutes=_settings.access_token_expire_minutes),
    )


def create_refresh_token(user_id: int) -> str:
    """签发 refresh 令牌（有效期 ``REFRESH_TOKEN_EXPIRE_DAYS``）。"""
    return _create_token(
        user_id,
        TOKEN_TYPE_REFRESH,
        timedelta(days=_settings.refresh_token_expire_days),
    )


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    """解码并校验 JWT。

    Args:
        token: JWT 字符串。
        expected_type: 期望的令牌类型（access / refresh）。

    Returns:
        JWT payload 字典。

    Raises:
        AppError: 过期（1002）/ 无效或类型不符（1001）。
    """
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            _settings.jwt_secret_key,
            algorithms=[_settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(ErrorCode.TOKEN_EXPIRED) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "认证令牌无效") from exc
    if payload.get("type") != expected_type:
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "认证令牌类型不符")
    return payload


def token_user_id(payload: dict[str, Any]) -> int:
    """从 JWT payload 提取 user_id（sub 声明）。"""
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "认证令牌缺少有效用户标识") from exc
