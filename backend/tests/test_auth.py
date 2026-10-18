"""认证授权测试（规格 §11.1 / 设计 §3.4）：登录/刷新/登出/me + 用户管理。"""

from app.core.errors import ErrorCode
from app.models import User
from tests.conftest import TEST_PASSWORD, auth_headers, create_user, login_headers, login_via_api


def _envelope(response) -> dict:
    """断言统一信封三键并返回。"""
    body = response.json()
    assert set(body.keys()) == {"code", "data", "message"}
    return body


def test_login_success_returns_token_pair(client, db) -> None:
    """登录成功：信封 code=0 + 双令牌字段齐全。"""
    create_user(db, username="lin.qy", password=TEST_PASSWORD)
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "lin.qy", "password": TEST_PASSWORD},
    )
    body = _envelope(response)
    assert response.status_code == 200
    assert body["code"] == 0
    data = body["data"]
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 1800  # access 30min（设计 §3.4）
    assert data["access_token"] and data["refresh_token"]
    assert data["access_token"] != data["refresh_token"]


def test_login_wrong_password_returns_1001(client, db) -> None:
    """密码错误：401 + code=1001（§8.3）。"""
    create_user(db, username="lin.qy")
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "lin.qy", "password": "wrong-pass"},
    )
    assert response.status_code == 401
    body = _envelope(response)
    assert body["code"] == int(ErrorCode.INVALID_CREDENTIALS)
    assert body["data"] is None


def test_login_unknown_user_returns_1001(client) -> None:
    """用户不存在：同样 1001（不泄露用户存在性）。"""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "ghost", "password": "whatever"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == 1001


def test_refresh_issues_new_access_token(client, db) -> None:
    """刷新：签发可用 access（同秒签发的 JWT 字符串可能相同，以可用性断言）。"""
    create_user(db, username="lin.qy")
    tokens = login_via_api(client, "lin.qy", TEST_PASSWORD)
    response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["access_token"]
    assert data["refresh_token"] == tokens["refresh_token"]
    # 新 access 可用
    me = client.get("/api/v1/users/me", headers=auth_headers(data["access_token"]))
    assert me.status_code == 200
    assert me.json()["data"]["username"] == "lin.qy"


def test_logout_revokes_refresh_token(client, db) -> None:
    """登出即吊销：吊销后 refresh 失效（401）。"""
    create_user(db, username="lin.qy")
    tokens = login_via_api(client, "lin.qy", TEST_PASSWORD)
    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers=auth_headers(tokens["access_token"]),
    )
    assert logout.status_code == 200
    assert logout.json()["code"] == 0
    # 吊销后的 refresh 不可再用
    retry = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert retry.status_code == 401
    assert retry.json()["code"] == int(ErrorCode.INVALID_CREDENTIALS)


def test_logout_is_idempotent(client, db) -> None:
    """重复登出/无效令牌登出均按成功处理（幂等）。"""
    create_user(db, username="lin.qy")
    tokens = login_via_api(client, "lin.qy", TEST_PASSWORD)
    headers = auth_headers(tokens["access_token"])
    first = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers=headers,
    )
    second = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": "not-a-real-token"},
        headers=headers,
    )
    assert first.status_code == second.status_code == 200


def test_me_returns_roles_and_projects(client, db) -> None:
    """me：全局角色 + 项目成员身份。"""
    user = create_user(db, username="lin.qy", role_codes=("ANNOTATOR", "REVIEWER"))
    client.post(
        "/api/v1/projects",
        json={"name": "牛只检测", "task_type": "detection"},
        headers=login_headers(client, "lin.qy"),
    )
    response = client.get("/api/v1/users/me", headers=login_headers(client, "lin.qy"))
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["id"] == user.id
    assert data["username"] == "lin.qy"
    assert set(data["global_roles"]) == {"ANNOTATOR", "REVIEWER"}
    assert len(data["projects"]) == 1
    assert data["projects"][0]["role_code"] == "ADMIN"  # 创建者自动 ADMIN


def test_me_requires_token(client) -> None:
    """缺少令牌：401 + 1001。"""
    response = client.get("/api/v1/users/me")
    assert response.status_code == 401
    assert response.json()["code"] == 1001


def test_users_list_requires_global_admin(client, db) -> None:
    """用户列表：非 ADMIN 403，ADMIN 200。"""
    create_user(db, username="annotator", role_codes=("ANNOTATOR",))
    create_user(db, username="admin", role_codes=("ADMIN",))
    denied = client.get("/api/v1/users", headers=login_headers(client, "annotator"))
    assert denied.status_code == 403
    assert denied.json()["code"] == int(ErrorCode.PERMISSION_DENIED)
    allowed = client.get("/api/v1/users", headers=login_headers(client, "admin"))
    assert allowed.status_code == 200
    assert allowed.json()["data"]["total"] >= 2


def test_create_user_duplicate_username_returns_1006(client, db) -> None:
    """重名创建：409 + 1006。"""
    create_user(db, username="lin.qy")
    create_user(db, username="admin", role_codes=("ADMIN",))
    response = client.post(
        "/api/v1/users",
        json={
            "username": "lin.qy",
            "password": TEST_PASSWORD,
            "display_name": "重复",
            "role_codes": ["ANNOTATOR"],
        },
        headers=login_headers(client, "admin"),
    )
    assert response.status_code == 409
    assert response.json()["code"] == int(ErrorCode.USERNAME_ALREADY_EXISTS)


def test_update_user_roles(client, db) -> None:
    """角色分配：整组替换生效。"""
    user = create_user(db, username="lin.qy", role_codes=("ANNOTATOR",))
    create_user(db, username="admin", role_codes=("ADMIN",))
    response = client.put(
        f"/api/v1/users/{user.id}/roles",
        json={"role_codes": ["REVIEWER", "TRAINER"]},
        headers=login_headers(client, "admin"),
    )
    assert response.status_code == 200
    assert set(response.json()["data"]["global_roles"]) == {"REVIEWER", "TRAINER"}
    # 测试会话需显式过期后重查（expire_on_commit=False 下 identity map 持有旧态）
    db.expire_all()
    refreshed = db.get(User, user.id)
    assert set(refreshed.role_codes) == {"REVIEWER", "TRAINER"}


def test_update_roles_rejects_unknown_code(client, db) -> None:
    """无效角色 code：400 + 9004。"""
    user = create_user(db, username="lin.qy")
    create_user(db, username="admin", role_codes=("ADMIN",))
    response = client.put(
        f"/api/v1/users/{user.id}/roles",
        json={"role_codes": ["NOT_A_ROLE"]},
        headers=login_headers(client, "admin"),
    )
    assert response.status_code == 400
    assert response.json()["code"] == int(ErrorCode.VALIDATION_ERROR)
