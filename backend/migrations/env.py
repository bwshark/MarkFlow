"""Alembic 运行环境（设计文档 §1.8 / §2.1）。

- 连接串从 ``app.core.config`` 注入（不依赖 ini 里的静态 URL）；
- ``target_metadata = Base.metadata``（``app/models/__init__.py`` 汇总全部 ORM
  供 autogenerate 发现，T02 落地；T01 骨架期容错降级为 None，仅做连通性校验）；
- 版本表 ``alembic_version``；业务数据迁移禁止走 Alembic（走 ``scripts/`` +
  ``schema_migration`` 表，规格 §6.3）。
"""

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# 保证 backend/ 根目录在 sys.path（从任意 cwd 运行 alembic 均可导入 app 包）
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402

settings = get_settings()

config = context.config
# 动态注入数据库 URL（覆盖 ini 中的兜底值）
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# T02 起由 app/models/__init__.py 汇总全部 ORM（autogenerate 依赖完整注册）；
# 用包级导入确保 14 张表全部进入 Base.metadata。
try:
    from app.models import Base as _Base  # noqa: E402

    target_metadata = _Base.metadata
except ModuleNotFoundError:
    target_metadata = None


def run_migrations_offline() -> None:
    """离线模式：直接输出 SQL 脚本（不连接数据库）。"""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式：连接数据库并执行迁移。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
