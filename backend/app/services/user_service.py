"""用户服务：用户 CRUD 与全局角色分配（设计 §3.6 / 规格 §11.1）。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.security import hash_password
from app.models.user import ROLE_CODES, Role, User, UserRole
from app.schemas.auth import UserCreate, UserOut, UserRolesUpdate
from app.schemas.common import Page, PageParams


class UserService:
    """用户管理服务（管理员端点）。"""

    @staticmethod
    def list_users(params: PageParams, db: Session) -> Page[UserOut]:
        """分页用户列表（含全局角色）。"""
        total = db.scalar(select(func.count()).select_from(User).where(User.deleted_at.is_(None)))
        users = (
            db.execute(
                select(User)
                .where(User.deleted_at.is_(None))
                .order_by(User.id.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
            .scalars()
            .all()
        )
        return Page[UserOut](
            items=[UserService._to_out(u) for u in users],
            total=total or 0,
            page=params.page,
            page_size=params.page_size,
        )

    @staticmethod
    def create_user(dto: UserCreate, db: Session) -> UserOut:
        """创建用户并分配全局角色。

        Raises:
            AppError: 用户名已存在（1006）/ 无效角色 code（9004）。
        """
        if db.execute(
            select(User.id).where(User.username == dto.username, User.deleted_at.is_(None))
        ).first():
            raise AppError(ErrorCode.USERNAME_ALREADY_EXISTS)
        roles = UserService._load_roles(dto.role_codes, db)
        user = User(
            username=dto.username,
            password_hash=hash_password(dto.password),
            display_name=dto.display_name,
            email=dto.email,
            status=1,
        )
        user.user_roles = [UserRole(role_id=role.id) for role in roles]
        db.add(user)
        db.commit()
        db.refresh(user)
        return UserService._to_out(user)

    @staticmethod
    def update_roles(user_id: int, dto: UserRolesUpdate, db: Session) -> UserOut:
        """整组替换用户全局角色。

        Raises:
            AppError: 用户不存在（1005）/ 无效角色 code（9004）。
        """
        user = db.get(User, user_id)
        if user is None or user.deleted_at is not None:
            raise AppError(ErrorCode.USER_NOT_FOUND)
        roles = UserService._load_roles(dto.role_codes, db)
        user.user_roles = [UserRole(role_id=role.id) for role in roles]
        db.commit()
        db.refresh(user)
        return UserService._to_out(user)

    # ------------------------------------------------------------

    @staticmethod
    def _load_roles(role_codes: list[str], db: Session) -> list[Role]:
        """按 code 加载角色实体，未知 code 显式拒绝。"""
        invalid = [code for code in role_codes if code not in ROLE_CODES]
        if invalid:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"无效角色 code：{', '.join(invalid)}（可选：{' / '.join(ROLE_CODES)}）",
            )
        roles = (
            db.execute(select(Role).where(Role.code.in_(role_codes)))
            .scalars()
            .all()
        )
        if len(roles) != len(set(role_codes)):
            raise AppError(ErrorCode.VALIDATION_ERROR, "角色尚未初始化（请先执行 scripts/init_db.py）")
        return roles

    @staticmethod
    def _to_out(user: User) -> UserOut:
        """ORM → UserOut。"""
        return UserOut(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            email=user.email,
            status=user.status,
            global_roles=user.role_codes,
            created_at=user.created_at,
        )
