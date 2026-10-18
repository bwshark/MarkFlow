"""认证服务：登录校验、令牌签发刷新、refresh 吊销（设计 §3.6 / 规格 §11.1）。

双令牌：access 30min（``create_access_token``）+ refresh 7d（落 ``refresh_token``
表，sha256 存哈希，可吊销）；登出即吊销（revoked=true）。
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.security import (
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    token_user_id,
    verify_password,
)
from app.models.project import ProjectMember
from app.models.user import RefreshToken, User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenPair,
    UserMe,
    UserProjectBrief,
)
from app.utils.hashing import sha256_hex


class AuthService:
    """认证授权服务（登录/刷新/登出/me）。"""

    @staticmethod
    def login(dto: LoginRequest, db: Session) -> TokenPair:
        """登录：校验凭证并签发双令牌。

        Raises:
            AppError: 凭证错误（1001）/ 账号禁用（1003）。
        """
        user = db.execute(
            select(User).where(User.username == dto.username, User.deleted_at.is_(None))
        ).scalar_one_or_none()
        if user is None or not verify_password(dto.password, user.password_hash):
            raise AppError(ErrorCode.INVALID_CREDENTIALS)
        if user.status != 1:
            raise AppError(ErrorCode.PERMISSION_DENIED, "账号已禁用")
        return AuthService._issue_token_pair(user, db)

    @staticmethod
    def refresh(dto: RefreshRequest, db: Session) -> TokenPair:
        """刷新：校验 refresh 令牌（JWT + 库内未吊销未过期）并签发新 access。"""
        payload = decode_token(dto.refresh_token, TOKEN_TYPE_REFRESH)
        user_id = token_user_id(payload)
        record = db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(dto.refresh_token))
        ).scalar_one_or_none()
        if record is None or record.revoked:
            raise AppError(ErrorCode.INVALID_CREDENTIALS, "刷新令牌已吊销")
        if record.expires_at <= datetime.now(UTC):
            raise AppError(ErrorCode.TOKEN_EXPIRED, "刷新令牌已过期")
        user = db.get(User, user_id)
        if user is None or user.deleted_at is not None or user.status != 1:
            raise AppError(ErrorCode.INVALID_CREDENTIALS, "用户不存在或登录状态失效")
        return TokenPair(
            access_token=create_access_token(user.id),
            refresh_token=dto.refresh_token,
            expires_in=AuthService._access_expires_in(),
        )

    @staticmethod
    def logout(dto: LogoutRequest, db: Session) -> None:
        """登出：吊销 refresh 令牌（幂等；无效/已吊销令牌按成功处理）。"""
        record = db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(dto.refresh_token))
        ).scalar_one_or_none()
        if record is not None and not record.revoked:
            record.revoked = True
            db.commit()

    @staticmethod
    def me(user: User, db: Session) -> UserMe:
        """当前用户信息：全局角色 + 项目成员身份（设计 §3.4 UserMe）。"""
        members = (
            db.execute(
                select(ProjectMember)
                .where(ProjectMember.user_id == user.id)
                .order_by(ProjectMember.project_id)
            )
            .scalars()
            .all()
        )
        return UserMe(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            email=user.email,
            global_roles=user.role_codes,
            projects=[UserProjectBrief(project_id=m.project_id, role_code=m.role_code) for m in members],
        )

    # ------------------------------------------------------------

    @staticmethod
    def _issue_token_pair(user: User, db: Session) -> TokenPair:
        """签发双令牌并落库 refresh 记录（事务随本方法提交）。"""
        access_token = create_access_token(user.id)
        refresh_token = create_refresh_token(user.id)
        payload = decode_token(refresh_token, TOKEN_TYPE_REFRESH)
        expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        db.add(
            RefreshToken(
                user_id=user.id,
                token_hash=sha256_hex(refresh_token),
                expires_at=expires_at,
                revoked=False,
            )
        )
        db.commit()
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=AuthService._access_expires_in(),
        )

    @staticmethod
    def _access_expires_in() -> int:
        """access 令牌有效期（秒）。"""
        from app.core.config import get_settings

        return get_settings().access_token_expire_minutes * 60
