"""数据库初始化：建库（如缺）→ alembic upgrade head → 种子角色与管理员（dev 用，设计 §2.1）。

用法（在 backend/ 目录）：：

    python -m scripts.init_db        # 推荐
    python scripts/init_db.py        # 亦可

环境变量覆盖（口令走 env，不落库到代码）：
    ``ADMIN_USERNAME`` / ``ADMIN_PASSWORD`` / ``ADMIN_DISPLAY_NAME``

口径（设计 §3.3 / 规格 §6.3）：
- 表结构一律走 Alembic 版本链，**禁止手工改库**；
- 只种子 5 个内置角色 + 1 个默认管理员，**不造业务假数据**；
- 幂等：角色按 code 去重，管理员按 username 去重（已存在则跳过）。
"""

import sys
from pathlib import Path

# 支持 `python scripts/init_db.py` 直接执行（把 backend/ 根加入 sys.path）
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from alembic import command as alembic_command  # noqa: E402
from alembic.config import Config as AlembicConfig  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.user import ROLE_CODES, Role, User, UserRole  # noqa: E402

ALEMBIC_INI = _BACKEND_ROOT / "migrations" / "alembic.ini"

# 5 个内置角色（规格 §10.1）
BUILTIN_ROLES: list[tuple[str, str, str]] = [
    ("ANNOTATOR", "标注员", "标注工作台：画框/修正/提交审核"),
    ("REVIEWER", "审核员", "审核台：通过/驳回"),
    ("TRAINER", "训练员", "训练队列与流水线执行"),
    ("QUALITY_ENGINEER", "质量工程师", "金标准集与质量度量"),
    ("ADMIN", "管理员", "用户/角色/系统管理"),
]

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_ADMIN_DISPLAY_NAME = "系统管理员"


def ensure_database() -> bool:
    """建库（如缺）：连 postgres 维护库执行 CREATE DATABASE。

    Returns:
        True 表示本次新建；False 表示已存在。
    """
    settings = get_settings()
    db_name = settings.database_url.rsplit("/", 1)[-1]
    maintenance_url = settings.database_url.rsplit("/", 1)[0] + "/postgres"
    engine = create_engine(maintenance_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            from sqlalchemy import text

            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": db_name},
            ).first()
            if exists:
                return False
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
            return True
    finally:
        engine.dispose()


def run_migrations() -> None:
    """执行 ``alembic upgrade head``（版本链建表）。"""
    config = AlembicConfig(str(ALEMBIC_INI))
    # env.py 从 app.core.config 动态注入 URL，此处无需设置
    alembic_command.upgrade(config, "head")


def seed_builtin_roles(session: Session) -> int:
    """种子 5 个内置角色（幂等），返回新建数量。"""
    existing = set(session.execute(select(Role.code)).scalars().all())
    created = 0
    for code, name, description in BUILTIN_ROLES:
        if code in existing:
            continue
        session.add(Role(code=code, name=name, description=description))
        created += 1
    session.commit()
    return created


def seed_admin_user(session: Session) -> User | None:
    """种子默认管理员（幂等；口令走 env 覆盖），返回新建用户或 None。"""
    import os

    username = os.getenv("ADMIN_USERNAME", DEFAULT_ADMIN_USERNAME)
    password = os.getenv("ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD)
    display_name = os.getenv("ADMIN_DISPLAY_NAME", DEFAULT_ADMIN_DISPLAY_NAME)

    if session.execute(select(User.id).where(User.username == username)).first():
        return None
    admin_role = session.execute(select(Role).where(Role.code == "ADMIN")).scalar_one()
    user = User(
        username=username,
        password_hash=hash_password(password),
        display_name=display_name,
        status=1,
    )
    user.user_roles = [UserRole(role_id=admin_role.id)]
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def init_db() -> None:
    """完整初始化流程（建库 → 迁移 → 种子）。"""
    settings = get_settings()
    created = ensure_database()
    print(f"[init_db] 数据库 {'已新建' if created else '已存在'}：{settings.database_url}")

    run_migrations()
    print("[init_db] alembic upgrade head 完成")

    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as session:
            roles_created = seed_builtin_roles(session)
            print(f"[init_db] 内置角色种子完成（新建 {roles_created} / 共 {len(ROLE_CODES)}）")
            admin = seed_admin_user(session)
            if admin is None:
                print("[init_db] 管理员已存在，跳过（口令不会被打扰）")
            else:
                print(
                    f"[init_db] 默认管理员已创建：{admin.username}"
                    f"（口令见环境变量 ADMIN_PASSWORD，默认 {DEFAULT_ADMIN_PASSWORD}，请登录后修改）"
                )
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        init_db()
    except AppError as exc:
        print(f"[init_db] 失败：{exc.message}（code={int(exc.code)}）", file=sys.stderr)
        sys.exit(1)
