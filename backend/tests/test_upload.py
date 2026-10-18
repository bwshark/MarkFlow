"""上传/文件管理测试（规格 §11.3 / T03）：单文件直传、分片流程、成员隔离。"""

from app.core.errors import ErrorCode
from tests.conftest import create_user, login_headers


def _create_project(client, headers, name: str = "牛只检测", task_type: str = "detection") -> dict:
    r = client.post("/api/v1/projects", json={"name": name, "task_type": task_type}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _create_dataset(client, headers, project_id: int, name: str = "训练集", kind: str = "image") -> dict:
    r = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        json={"name": name, "kind": kind},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_single_file_upload_creates_image(client, db) -> None:
    """单文件直传：落库 image 记录并自增 dataset.file_count / 置就绪。"""
    create_user(db, username="u1", role_codes=("ANNOTATOR",))
    headers = login_headers(client, "u1")
    proj = _create_project(client, headers)
    ds = _create_dataset(client, headers, proj["id"])

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    r = client.post(
        f"/api/v1/datasets/{ds['id']}/files",
        files={"file": ("cat.png", png, "image/png")},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    img = r.json()["data"]["image"]
    assert img["filename"] == "cat.png"
    assert img["file_size"] == len(png)
    assert img["annotation_status"] == "unannotated"

    det = client.get(f"/api/v1/datasets/{ds['id']}", headers=headers).json()["data"]
    assert det["file_count"] == 1
    assert det["status"] == 2


def test_upload_requires_membership(client, db) -> None:
    """非项目成员上传：403 + NOT_PROJECT_MEMBER。"""
    create_user(db, username="owner", role_codes=("ANNOTATOR",))
    create_user(db, username="out", role_codes=("ANNOTATOR",))
    oh = login_headers(client, "owner")
    ph = login_headers(client, "out")
    proj = _create_project(client, oh)
    ds = _create_dataset(client, oh, proj["id"])

    r = client.post(
        f"/api/v1/datasets/{ds['id']}/files",
        files={"file": ("a.png", b"x", "image/png")},
        headers=ph,
    )
    assert r.status_code == 403
    assert r.json()["code"] == int(ErrorCode.NOT_PROJECT_MEMBER)


def test_upload_rejects_disallowed_type(client, db) -> None:
    """类型白名单：视频数据集拒绝非视频文件。"""
    create_user(db, username="u3", role_codes=("ANNOTATOR",))
    headers = login_headers(client, "u3")
    proj = _create_project(client, headers)
    ds = _create_dataset(client, headers, proj["id"], kind="video")

    r = client.post(
        f"/api/v1/datasets/{ds['id']}/files",
        files={"file": ("a.png", b"x", "image/png")},
        headers=headers,
    )
    assert r.status_code == 400
    assert r.json()["code"] == int(ErrorCode.FILE_TYPE_NOT_ALLOWED)


def test_chunked_upload_flow(client, db) -> None:
    """分片上传：init -> 逐片 PUT -> complete，整体还原且大小一致。"""
    create_user(db, username="u2", role_codes=("ANNOTATOR",))
    headers = login_headers(client, "u2")
    proj = _create_project(client, headers)
    ds = _create_dataset(client, headers, proj["id"])

    content = b"markflow-chunked-payload-" * 500
    init = client.post(
        f"/api/v1/datasets/{ds['id']}/upload/init",
        json={"filename": "big.png", "total_size": len(content)},
        headers=headers,
    ).json()["data"]
    assert init["total_chunks"] >= 1
    chunk_size = init["chunk_size"]

    for i in range(init["total_chunks"]):
        piece = content[i * chunk_size : (i + 1) * chunk_size]
        r = client.put(
            f"/api/v1/datasets/{ds['id']}/upload/{init['upload_id']}/chunks/{i}",
            files={"file": ("x", piece, "application/octet-stream")},
            headers=headers,
        )
        assert r.status_code == 200, r.text

    comp = client.post(
        f"/api/v1/datasets/{ds['id']}/upload/{init['upload_id']}/complete",
        headers=headers,
    )
    assert comp.status_code == 200, comp.text
    img = comp.json()["data"]["image"]
    assert img["file_size"] == len(content)
