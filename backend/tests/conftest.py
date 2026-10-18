"""pytest 公共 fixture（设计 §2.1：测试库、临时 storage、令牌）。

测试数据库策略：**每个测试函数 drop_all + create_all + 重播种角色**（函数级 schema 重建）。
理由：① TestClient 每个请求经依赖注入取新 Session，跨请求的 transactional rollback
不可行；② 14 张空表重建耗时在 PostgreSQL 上为百毫秒级，隔离性完全、无残留数据；
③ 开发库 ``markflow`` 与测试库 ``markflow_test`` 物理隔离，绝不被测试污染。

库准备（一次性）：``docker exec markflow-postgres createdb -U markflow markflow_test``。
DATABASE_URL 在导入 app 前指向测试库（环境变量优先于默认值）。
"""

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

# 必须在导入 app 之前设置：指向测试库（规格：不得污染 markflow 开发库）
os.environ["DATABASE_URL"] = "postgresql+psycopg://markflow:markflow@localhost:5433/markflow_test"
# T03：上传/存储落盘隔离到临时目录，避免污染后端仓库
os.environ["STORAGE_ROOT"] = tempfile.mkdtemp(prefix="markflow_test_storage_")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.main import app  # noqa: E402
from app.models import Base, Role, User  # noqa: E402
from app.schemas.auth import LoginRequest  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402
from app.services.user_service import UserService  # noqa: E402

TEST_PASSWORD = "test-pass-123"

# 5 个内置角色（规格 §10.1：ANNOTATOR/REVIEWER/TRAINER/QUALITY_ENGINEER/ADMIN）
BUILTIN_ROLES: list[tuple[str, str, str]] = [
    ("ANNOTATOR", "标注员", "标注工作台：画框/修正/提交审核"),
    ("REVIEWER", "审核员", "审核台：通过/驳回"),
    ("TRAINER", "训练员", "训练队列与流水线执行"),
    ("QUALITY_ENGINEER", "质量工程师", "金标准集与质量度量"),
    ("ADMIN", "管理员", "用户/角色/系统管理"),
]


@pytest.fixture(autouse=True)
def reset_db() -> Iterator[None]:
    """每个测试重建 schema 并播种内置角色（隔离、无残留）。

    同时给每个测试换一份全新的 STORAGE_ROOT：dataset.id 每个测试都从 1 开始，
    若复用同一存储目录，上一轮同名素材会触发重命名，污染导入/导出的文件名匹配。
    """
    from app.core.config import get_settings
    from app.core.deps import _get_engine

    settings = get_settings()
    previous_root = Path(settings.storage_root)
    settings.storage_root = Path(tempfile.mkdtemp(prefix="markflow_test_storage_"))

    engine, _ = _get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for code, name, description in BUILTIN_ROLES:
            session.add(Role(code=code, name=name, description=description))
        session.commit()
    yield

    shutil.rmtree(settings.storage_root, ignore_errors=True)
    settings.storage_root = previous_root


@pytest.fixture
def db() -> Iterator[Session]:
    """直连测试库的 Session（测试内种子数据用）。"""
    from app.core.deps import _get_engine

    _, session_local = _get_engine()
    session = session_local()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> TestClient:
    """HTTP 测试客户端（指向测试库）。"""
    return TestClient(app)


def create_user(
    db: Session,
    username: str = "lin.qy",
    password: str = TEST_PASSWORD,
    role_codes: tuple[str, ...] = ("ANNOTATOR",),
    display_name: str = "林清越",
) -> User:
    """测试辅助：创建用户并分配全局角色（提交后返回已刷新实体）。"""
    from app.schemas.auth import UserCreate

    return _user_from_out(
        UserService.create_user(
            UserCreate(
                username=username,
                password=password,
                display_name=display_name,
                role_codes=list(role_codes),
            ),
            db,
        ),
        db,
    )


def _user_from_out(out: object, db: Session) -> User:
    """UserOut → User 实体（回查）。"""
    return db.get(User, out.id)  # type: ignore[attr-defined]


def login_via_api(client: TestClient, username: str, password: str) -> dict[str, object]:
    """测试辅助：经 API 登录，返回 data（TokenPair dict）。"""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]  # type: ignore[return-value]


def auth_headers(access_token: str) -> dict[str, str]:
    """测试辅助：Bearer 头。"""
    return {"Authorization": f"Bearer {access_token}"}


def login_headers(client: TestClient, username: str, password: str = TEST_PASSWORD) -> dict[str, str]:
    """测试辅助：登录并直接取 Bearer 头。"""
    tokens = login_via_api(client, username, password)
    return auth_headers(str(tokens["access_token"]))


# 直连 service 的登录助手（部分单测不走 HTTP）
def login_service(db: Session, username: str, password: str = TEST_PASSWORD) -> object:
    """测试辅助：service 层登录。"""
    return AuthService.login(LoginRequest(username=username, password=password), db)
