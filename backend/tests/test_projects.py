"""项目/数据集/类别测试（规格 §11.2/§11.3/§11.4）：CRUD + 隔离 + 锁定 + 角色矩阵。"""

import pytest

from app.core.errors import ErrorCode
from tests.conftest import create_user, login_headers

ALL_ROLES = ["ANNOTATOR", "REVIEWER", "TRAINER", "QUALITY_ENGINEER", "ADMIN"]


@pytest.fixture
def owner(client, db):
    """项目创建者（全局 ANNOTATOR + 项目 ADMIN）。"""
    user = create_user(db, username="owner", role_codes=("ANNOTATOR",))
    return user, login_headers(client, "owner")


def _create_project(client, headers, name: str = "牛只检测", task_type: str = "detection"):
    """辅助：创建项目并返回 data。"""
    response = client.post(
        "/api/v1/projects",
        json={"name": name, "task_type": task_type},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


# ---------------------------------------------------------------- 项目 CRUD


def test_create_project_locks_task_type(client, owner) -> None:
    """创建项目：owner 自动成为 ADMIN 成员；task_type 锁定。"""
    _, headers = owner
    data = _create_project(client, headers)
    assert data["task_type"] == "detection"
    assert data["status"] == 1
    assert data["my_role"] == "ADMIN"
    assert data["storage_path"] == f"projects/{data['id']}"

    # 更新携带 task_type → 2002 显式拒绝（F-P0-01）
    rejected = client.put(
        f"/api/v1/projects/{data['id']}",
        json={"name": "改名", "task_type": "segmentation"},
        headers=headers,
    )
    assert rejected.status_code == 409
    assert rejected.json()["code"] == int(ErrorCode.TASK_TYPE_LOCKED)


def test_create_project_rejects_invalid_task_type(client, owner) -> None:
    """非法 task_type：400 + 9004。"""
    _, headers = owner
    response = client.post(
        "/api/v1/projects",
        json={"name": "坏项目", "task_type": "classification"},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["code"] == int(ErrorCode.VALIDATION_ERROR)


def test_list_projects_returns_memberships(client, owner) -> None:
    """我的项目列表：含我的角色。"""
    _, headers = owner
    _create_project(client, headers, name="项目A")
    _create_project(client, headers, name="项目B")
    response = client.get("/api/v1/projects", headers=headers)
    assert response.status_code == 200
    body = response.json()["data"]
    assert body["total"] == 2
    assert {item["name"] for item in body["items"]} == {"项目A", "项目B"}
    assert all(item["my_role"] == "ADMIN" for item in body["items"])


def test_project_isolation_hides_existence(client, owner, db) -> None:
    """项目隔离：非成员（含项目不存在）统一 403，不泄露存在性。"""
    _, headers = owner
    project = _create_project(client, headers)
    create_user(db, username="outsider")
    outsider_headers = login_headers(client, "outsider")

    for target in (project["id"], 999999):
        detail = client.get(f"/api/v1/projects/{target}", headers=outsider_headers)
        assert detail.status_code == 403
        assert detail.json()["code"] == int(ErrorCode.NOT_PROJECT_MEMBER)
        update = client.put(
            f"/api/v1/projects/{target}",
            json={"name": "x"},
            headers=outsider_headers,
        )
        assert update.status_code == 403


def test_project_update_requires_project_admin(client, owner, db) -> None:
    """编辑项目：项目内非 ADMIN 拒绝，ADMIN 允许。"""
    _, headers = owner
    project = _create_project(client, headers)
    member = create_user(db, username="annotator_only", role_codes=("ANNOTATOR",))
    client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": member.id, "role_code": "ANNOTATOR"},
        headers=headers,
    )
    member_headers = login_headers(client, "annotator_only")

    denied = client.put(
        f"/api/v1/projects/{project['id']}",
        json={"name": "新名"},
        headers=member_headers,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == int(ErrorCode.PERMISSION_DENIED)

    allowed = client.put(
        f"/api/v1/projects/{project['id']}",
        json={"name": "新名", "description": "描述"},
        headers=headers,
    )
    assert allowed.status_code == 200
    assert allowed.json()["data"]["name"] == "新名"
    # task_type 未被改动
    assert allowed.json()["data"]["task_type"] == "detection"


def test_project_role_takes_precedence_over_global(client, owner, db) -> None:
    """项目内角色优先：全局 ADMIN 但项目内 ANNOTATOR → 编辑被拒。"""
    _, headers = owner
    project = _create_project(client, headers)
    global_admin = create_user(db, username="global_admin", role_codes=("ADMIN",))
    client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": global_admin.id, "role_code": "ANNOTATOR"},
        headers=headers,
    )
    response = client.put(
        f"/api/v1/projects/{project['id']}",
        json={"name": "越权改名"},
        headers=login_headers(client, "global_admin"),
    )
    assert response.status_code == 403


def test_members_add_duplicate_and_remove(client, owner, db) -> None:
    """成员管理：添加/重复 2003/移除/移除创建者拒绝/移除不存在 2004。"""
    _, headers = owner
    project = _create_project(client, headers)
    member = create_user(db, username="reviewer", role_codes=("REVIEWER",))

    added = client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": member.id, "role_code": "REVIEWER"},
        headers=headers,
    )
    assert added.status_code == 200
    assert added.json()["data"]["role_code"] == "REVIEWER"

    duplicate = client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": member.id, "role_code": "REVIEWER"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == int(ErrorCode.MEMBER_ALREADY_EXISTS)

    # 未知用户 → 1005
    unknown = client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": 999999, "role_code": "REVIEWER"},
        headers=headers,
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == int(ErrorCode.USER_NOT_FOUND)

    # 移除创建者被拒
    remove_owner = client.delete(
        f"/api/v1/projects/{project['id']}/members/{owner[0].id}",
        headers=headers,
    )
    assert remove_owner.status_code == 403

    # 移除不存在成员 → 2004
    remove_missing = client.delete(
        f"/api/v1/projects/{project['id']}/members/999999",
        headers=headers,
    )
    assert remove_missing.status_code == 404
    assert remove_missing.json()["code"] == int(ErrorCode.PROJECT_MEMBER_NOT_FOUND)

    # 正常移除
    removed = client.delete(
        f"/api/v1/projects/{project['id']}/members/{member.id}",
        headers=headers,
    )
    assert removed.status_code == 200


def test_archive_project(client, owner) -> None:
    """归档：status → 2。"""
    _, headers = owner
    project = _create_project(client, headers)
    response = client.post(f"/api/v1/projects/{project['id']}/archive", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["status"] == 2


# ---------------------------------------------------------------- 角色矩阵（验收点 ⑤）


@pytest.mark.parametrize("role", ALL_ROLES)
def test_role_matrix_project_endpoints(client, db, role: str) -> None:
    """五角色 × 典型端点允许/拒绝矩阵。

    - 项目编辑 / 成员管理 / 归档：仅项目 ADMIN 允许；
    - 数据集创建：任何项目角色允许（成员即可）；
    - 全局 /users：仅全局 ADMIN 允许。
    """
    owner_user = create_user(db, username=f"owner_{role}", role_codes=("ADMIN",))
    headers = login_headers(client, f"owner_{role}")
    project = _create_project(client, headers, name=f"项目-{role}")

    member = create_user(db, username=f"user_{role}", role_codes=(role,))
    client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": member.id, "role_code": role},
        headers=headers,
    )
    role_headers = login_headers(client, f"user_{role}")

    # 项目编辑：仅 ADMIN
    edit = client.put(
        f"/api/v1/projects/{project['id']}",
        json={"name": "矩阵改名"},
        headers=role_headers,
    )
    assert edit.status_code == (200 if role == "ADMIN" else 403)

    # 成员管理：仅 ADMIN（owner 已是成员，ADMIN 操作返回 409 亦属允许路径）
    add = client.post(
        f"/api/v1/projects/{project['id']}/members",
        json={"user_id": owner_user.id, "role_code": "ANNOTATOR"},
        headers=role_headers,
    )
    if role == "ADMIN":
        assert add.status_code in (200, 409)
    else:
        assert add.status_code == 403

    # 归档：仅 ADMIN
    archive = client.post(f"/api/v1/projects/{project['id']}/archive", headers=role_headers)
    assert archive.status_code == (200 if role == "ADMIN" else 403)

    # 数据集创建：任何项目角色均可
    dataset = client.post(
        f"/api/v1/projects/{project['id']}/datasets",
        json={"name": "数据集", "kind": "image"},
        headers=role_headers,
    )
    assert dataset.status_code == 200

    # 全局用户列表：仅全局 ADMIN
    users = client.get("/api/v1/users", headers=role_headers)
    assert users.status_code == (200 if role == "ADMIN" else 403)


# ---------------------------------------------------------------- 数据集 CRUD


def test_dataset_crud_and_isolation(client, owner, db) -> None:
    """数据集 CRUD + 统计 + 项目隔离。"""
    _, headers = owner
    project = _create_project(client, headers)

    created = client.post(
        f"/api/v1/projects/{project['id']}/datasets",
        json={"name": "现场采集", "kind": "image"},
        headers=headers,
    )
    assert created.status_code == 200
    dataset = created.json()["data"]
    assert dataset["source_path"] == f"projects/{project['id']}/datasets/{dataset['id']}"
    assert dataset["status"] == 1
    assert dataset["split_ratio"] == "8:1:1"
    assert dataset["stats"]["file_count"] == 0

    listed = client.get(
        f"/api/v1/projects/{project['id']}/datasets", headers=headers
    )
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 1

    detail = client.get(f"/api/v1/datasets/{dataset['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["name"] == "现场采集"

    # 非成员访问数据集 → 403（删除前检查：软删除后按 404 处理）
    create_user(db, username="ds_outsider")
    denied = client.get(
        f"/api/v1/datasets/{dataset['id']}",
        headers=login_headers(client, "ds_outsider"),
    )
    assert denied.status_code == 403

    updated = client.put(
        f"/api/v1/datasets/{dataset['id']}",
        json={"split_ratio": "7:2:1", "status": 2},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["split_ratio"] == "7:2:1"
    assert updated.json()["data"]["status"] == 2

    # 非法 split_ratio → 400
    bad = client.put(
        f"/api/v1/datasets/{dataset['id']}",
        json={"split_ratio": "abc"},
        headers=headers,
    )
    assert bad.status_code == 400

    deleted = client.delete(f"/api/v1/datasets/{dataset['id']}", headers=headers)
    assert deleted.status_code == 200
    gone = client.get(f"/api/v1/datasets/{dataset['id']}", headers=headers)
    assert gone.status_code == 404
    assert gone.json()["code"] == int(ErrorCode.DATASET_NOT_FOUND)


def test_dataset_stats_endpoint(client, owner) -> None:
    """stats 端点返回统一结构（空数据集全零）。"""
    _, headers = owner
    project = _create_project(client, headers)
    dataset = client.post(
        f"/api/v1/projects/{project['id']}/datasets",
        json={"name": "统计", "kind": "image"},
        headers=headers,
    ).json()["data"]
    response = client.get(f"/api/v1/datasets/{dataset['id']}/stats", headers=headers)
    assert response.status_code == 200
    stats = response.json()["data"]
    assert stats == {
        "file_count": 0,
        "annotation_count": 0,
        "category_distribution": [],
        "empty_annotation_count": 0,
    }


# ---------------------------------------------------------------- 类别 CRUD


def test_category_crud_and_schema_migration(client, owner, db) -> None:
    """类别 CRUD + 重命名写 schema_migration + 重名 4005 + 隔离。"""
    _, headers = owner
    project = _create_project(client, headers)

    created = client.post(
        "/api/v1/categories",
        json={"project_id": project["id"], "name": "cattle", "color": "#4C8DFF"},
        headers=headers,
    )
    assert created.status_code == 200
    category = created.json()["data"]
    assert category["enabled"] is True

    duplicate = client.post(
        "/api/v1/categories",
        json={"project_id": project["id"], "name": "cattle"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == int(ErrorCode.CATEGORY_ALREADY_EXISTS)

    listed = client.get(
        "/api/v1/categories", params={"project_id": project["id"]}, headers=headers
    )
    assert listed.status_code == 200
    assert len(listed.json()["data"]) == 1

    renamed = client.put(
        f"/api/v1/categories/{category['id']}",
        json={"name": "cow"},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["name"] == "cow"

    # 重命名应留下 schema_migration 业务迁移记录（规格 §6.3）
    from sqlalchemy import select

    from app.models.dataset import SchemaMigration

    migrations = db.execute(select(SchemaMigration)).scalars().all()
    assert len(migrations) == 1
    assert migrations[0].migration_map == {"cattle": "cow"}

    disabled = client.put(
        f"/api/v1/categories/{category['id']}",
        json={"enabled": False},
        headers=headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["data"]["enabled"] is False

    deleted = client.delete(f"/api/v1/categories/{category['id']}", headers=headers)
    assert deleted.status_code == 200
    missing = client.put(
        f"/api/v1/categories/{category['id']}",
        json={"name": "x"},
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == int(ErrorCode.CATEGORY_NOT_FOUND)

    # 非成员操作类别 → 403
    create_user(db, username="cat_outsider")
    denied = client.get(
        "/api/v1/categories", params={"project_id": project["id"]},
        headers=login_headers(client, "cat_outsider"),
    )
    assert denied.status_code == 403
