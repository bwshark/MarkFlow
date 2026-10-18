"""图片素材端点测试（规格 §11.4）：列表 / 状态过滤 / 二进制取图 / 权限隔离。"""

from __future__ import annotations

import io

from PIL import Image as PILImage

from app.core.errors import AppError, ErrorCode
from tests.conftest import create_user, login_headers


def _png(width: int = 40, height: int = 30, color: tuple[int, int, int] = (30, 90, 160)) -> bytes:
    """生成真实 PNG 字节。"""
    buffer = io.BytesIO()
    PILImage.new("RGB", (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _bootstrap(client, db, username: str = "img.u1"):
    """建用户 → 项目 → 类别 → 数据集，返回 (headers, dataset, category)。"""
    create_user(db, username=username, role_codes=("ANNOTATOR", "REVIEWER"))
    headers = login_headers(client, username)
    project = client.post(
        "/api/v1/projects", json={"name": "牛只检测", "task_type": "detection"}, headers=headers
    ).json()["data"]
    category = client.post(
        "/api/v1/categories",
        json={"project_id": project["id"], "name": "cattle"},
        headers=headers,
    ).json()["data"]
    dataset = client.post(
        f"/api/v1/projects/{project['id']}/datasets",
        json={"name": "训练集", "kind": "image"},
        headers=headers,
    ).json()["data"]
    return headers, dataset, category


def _upload(client, headers, dataset_id: int, name: str, size: tuple[int, int] = (40, 30)) -> dict:
    """上传一张 PNG 并返回 image 元数据。"""
    r = client.post(
        f"/api/v1/datasets/{dataset_id}/files",
        files={"file": (name, _png(*size), "image/png")},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]["image"]


def test_list_files_returns_metadata(client, db) -> None:
    """列表返回元数据与尺寸，按 id 升序，标注数初始为 0。"""
    headers, dataset, _ = _bootstrap(client, db)
    _upload(client, headers, dataset["id"], "a.png", (40, 30))
    _upload(client, headers, dataset["id"], "b.png", (60, 50))

    r = client.get(f"/api/v1/datasets/{dataset['id']}/files", headers=headers)
    assert r.status_code == 200, r.text
    page = r.json()["data"]
    assert page["total"] == 2
    assert [item["filename"] for item in page["items"]] == ["a.png", "b.png"]
    first = page["items"][0]
    assert first["width"] == 40 and first["height"] == 30
    assert first["annotation_count"] == 0
    assert first["annotation_version"] == 0
    assert first["annotation_status"] == "unannotated"


def test_list_files_pagination_and_keyword(client, db) -> None:
    """分页与文件名搜索。"""
    headers, dataset, _ = _bootstrap(client, db)
    for index in range(5):
        _upload(client, headers, dataset["id"], f"cow_{index}.png")

    page1 = client.get(
        f"/api/v1/datasets/{dataset['id']}/files",
        params={"page": 1, "page_size": 2},
        headers=headers,
    ).json()["data"]
    assert page1["total"] == 5 and len(page1["items"]) == 2

    found = client.get(
        f"/api/v1/datasets/{dataset['id']}/files",
        params={"keyword": "cow_3"},
        headers=headers,
    ).json()["data"]
    assert found["total"] == 1
    assert found["items"][0]["filename"] == "cow_3.png"


def test_list_files_filter_by_status(client, db) -> None:
    """状态过滤：标注并提交后进入 pending_review。"""
    headers, dataset, category = _bootstrap(client, db)
    image = _upload(client, headers, dataset["id"], "cow.png")
    _upload(client, headers, dataset["id"], "empty.png")

    saved = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": [0.5, 0.5, 0.2, 0.2]}]},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/v1/images/{image['id']}/submit", headers=headers).status_code == 200

    pending = client.get(
        f"/api/v1/datasets/{dataset['id']}/files",
        params={"status": "pending_review"},
        headers=headers,
    ).json()["data"]
    assert pending["total"] == 1
    assert pending["items"][0]["id"] == image["id"]
    assert pending["items"][0]["annotation_count"] == 1
    assert pending["items"][0]["annotation_version"] == 1

    bad = client.get(
        f"/api/v1/datasets/{dataset['id']}/files",
        params={"status": "nope"},
        headers=headers,
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == ErrorCode.VALIDATION_ERROR


def test_image_file_returns_binary(client, db) -> None:
    """取图返回原始二进制，内容与上传一致。"""
    headers, dataset, _ = _bootstrap(client, db)
    payload = _png(64, 48)
    image = client.post(
        f"/api/v1/datasets/{dataset['id']}/files",
        files={"file": ("raw.png", payload, "image/png")},
        headers=headers,
    ).json()["data"]["image"]

    r = client.get(f"/api/v1/images/{image['id']}/file", headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/png"
    assert r.content == payload
    assert "etag" in {key.lower() for key in r.headers}


def test_image_detail(client, db) -> None:
    """单图元信息可用于深链定位。"""
    headers, dataset, _ = _bootstrap(client, db)
    image = _upload(client, headers, dataset["id"], "deep.png", (32, 24))

    r = client.get(f"/api/v1/images/{image['id']}", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["id"] == image["id"]
    assert data["dataset_id"] == dataset["id"]
    assert data["width"] == 32 and data["height"] == 24


def test_images_require_membership(client, db) -> None:
    """非成员：列表与取图均 403。"""
    owner_headers, dataset, _ = _bootstrap(client, db, "img.owner")
    image = _upload(client, owner_headers, dataset["id"], "secret.png")

    create_user(db, username="img.out", role_codes=("ANNOTATOR",))
    out_headers = login_headers(client, "img.out")

    listed = client.get(f"/api/v1/datasets/{dataset['id']}/files", headers=out_headers)
    assert listed.status_code == 403
    assert listed.json()["code"] == ErrorCode.NOT_PROJECT_MEMBER

    fetched = client.get(f"/api/v1/images/{image['id']}/file", headers=out_headers)
    assert fetched.status_code == 403

    detail = client.get(f"/api/v1/images/{image['id']}", headers=out_headers)
    assert detail.status_code == 403


def test_image_file_missing_on_disk(client, db) -> None:
    """磁盘文件缺失：404 IMAGE_NOT_FOUND（而非 500）。"""
    from pathlib import Path

    headers, dataset, _ = _bootstrap(client, db)
    image = _upload(client, headers, dataset["id"], "gone.png", (20, 20))

    from app.models.dataset import Image as ImageModel

    row = db.get(ImageModel, image["id"])
    Path(row.file_path).unlink()

    r = client.get(f"/api/v1/images/{image['id']}/file", headers=headers)
    assert r.status_code == 404
    assert r.json()["code"] == ErrorCode.IMAGE_NOT_FOUND


def test_resolve_file_supports_legacy_relative_paths(db) -> None:
    """历史数据可能是相对路径：相对存储根 / 带 storage 前缀都能解析，越界仍拦截。"""
    import pytest

    from app.core.storage import storage_root
    from app.models.dataset import Image as ImageModel
    from app.services.image_service import ImageService

    root = storage_root()
    target = root / "projects" / "9" / "datasets" / "9" / "legacy.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"legacy")

    row = ImageModel(
        dataset_id=9,
        filename="legacy.png",
        file_path="projects/9/datasets/9/legacy.png",
        width=16,
        height=16,
    )
    assert ImageService.resolve_file(row) == target.resolve()

    row.file_path = f"{root.name}/projects/9/datasets/9/legacy.png"
    assert ImageService.resolve_file(row) == target.resolve()

    row.file_path = "../../../../etc/passwd"
    with pytest.raises(AppError) as err:
        ImageService.resolve_file(row)
    assert err.value.code == ErrorCode.PATH_TRAVERSAL_BLOCKED
