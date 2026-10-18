"""导入 / 导出 / 快照测试（规格 F-P0-06 / F-P0-07 / §6.2 / §11.3）。"""

from __future__ import annotations

import io
import json
import zipfile

from PIL import Image as PILImage
from sqlalchemy import select

from app.core.errors import ErrorCode
from app.models.annotation import Annotation
from app.models.dataset import Image
from tests.conftest import create_user, login_headers

# ------------------------------------------------------------
# 辅助
# ------------------------------------------------------------


def _png(width: int = 64, height: int = 48) -> bytes:
    """生成真实 PNG（供 Pillow 读取尺寸）。"""
    buffer = io.BytesIO()
    PILImage.new("RGB", (width, height), (12, 34, 56)).save(buffer, format="PNG")
    return buffer.getvalue()


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    """把 {路径: 内容} 打包为 ZIP 字节流。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _bootstrap(client, db, username: str = "tr.u1"):
    """建用户 → 项目 → 数据集，返回 (headers, project, dataset)。"""
    create_user(db, username=username, role_codes=("ANNOTATOR", "TRAINER"))
    headers = login_headers(client, username)
    project = client.post(
        "/api/v1/projects",
        json={"name": "牛只检测", "task_type": "detection"},
        headers=headers,
    ).json()["data"]
    dataset = client.post(
        f"/api/v1/projects/{project['id']}/datasets",
        json={"name": "训练集", "kind": "image"},
        headers=headers,
    ).json()["data"]
    return headers, project, dataset


def _category(client, headers, project_id: int, name: str) -> dict:
    response = client.post(
        "/api/v1/categories",
        json={"project_id": project_id, "name": name},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _upload(client, headers, dataset_id: int, name: str, width: int = 64, height: int = 48) -> dict:
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/files",
        files={"file": (name, _png(width, height), "image/png")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["image"]


def _annotate(db, image_id: int, category_id: int, box: tuple = (0.5, 0.5, 0.4, 0.4)) -> None:
    """直连库写入标注（标注写接口属 M2，此处仅构造导出数据）。"""
    db.add(
        Annotation(
            image_id=image_id,
            category_id=category_id,
            shape_type="box",
            geometry_json=list(box),
            source="manual",
            provenance_json={"source": "manual"},
        )
    )
    db.commit()


def _annotations_of(db, dataset_id: int) -> list[Annotation]:
    """数据集下全部标注（跨图片）。"""
    return list(
        db.execute(
            select(Annotation)
            .join(Image, Image.id == Annotation.image_id)
            .where(Image.dataset_id == dataset_id)
        )
        .scalars()
        .all()
    )


# ------------------------------------------------------------
# 划分
# ------------------------------------------------------------


def test_split_persists_and_is_deterministic(client, db) -> None:
    """划分：落库到 image.split，统计齐全且重复调用结果一致。"""
    headers, _, dataset = _bootstrap(client, db)
    for index in range(6):
        _upload(client, headers, dataset["id"], f"cow_{index}.png")

    first = client.post(
        f"/api/v1/datasets/{dataset['id']}/split",
        json={"ratio": "8:1:1"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    payload = first.json()["data"]
    assert payload["total"] == 6
    assert sum(payload["counts"].values()) == 6
    assert payload["counts"]["train"] == 4

    def snapshot_splits() -> dict[int, str]:
        rows = db.execute(select(Image).where(Image.dataset_id == dataset["id"])).scalars().all()
        return {row.id: row.split for row in rows}

    before = snapshot_splits()

    again = client.post(
        f"/api/v1/datasets/{dataset['id']}/split",
        json={"ratio": "8:1:1"},
        headers=headers,
    )
    assert again.status_code == 200, again.text
    assert snapshot_splits() == before

    detail = client.get(f"/api/v1/datasets/{dataset['id']}", headers=headers).json()["data"]
    assert detail["split_ratio"] == "8:1:1"


# ------------------------------------------------------------
# 导出
# ------------------------------------------------------------


def test_export_yolo_zip_with_snapshot(client, db) -> None:
    """YOLO 导出：ZIP 结构完整、附带 manifest、并自动创建快照。"""
    headers, project, dataset = _bootstrap(client, db)
    cattle = _category(client, headers, project["id"], "cattle")
    image = _upload(client, headers, dataset["id"], "cow_a.png")
    _upload(client, headers, dataset["id"], "cow_b.png")
    _annotate(db, image["id"], cattle["id"])

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/export",
        json={"format": "yolo"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    snapshot_id = response.headers.get("X-MarkFlow-Snapshot-Id")
    assert snapshot_id and int(snapshot_id) > 0
    assert len(response.headers["X-MarkFlow-Fingerprint"]) == 64

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        assert "data.yaml" in names
        assert "snapshot_manifest.json" in names
        assert "export_report.json" in names
        assert any(name.startswith("labels/") and name.endswith(".txt") for name in names)
        assert any(name == "images/train/cow_a.png" or name == "images/val/cow_a.png" for name in names)

        manifest = json.loads(archive.read("snapshot_manifest.json"))
        assert manifest["fingerprint"] == response.headers["X-MarkFlow-Fingerprint"]
        assert manifest["counts"]["files"] == 2

        label_name = next(name for name in names if name.endswith("cow_a.txt"))
        line = archive.read(label_name).decode("utf-8").strip()
        assert line.startswith("0 ")

        yaml_text = archive.read("data.yaml").decode("utf-8")
        assert "cattle" in yaml_text

    listed = client.get(f"/api/v1/datasets/{dataset['id']}/snapshots", headers=headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["data"]) == 1
    assert listed.json()["data"][0]["version"] == 1

    detail = client.get(f"/api/v1/snapshots/{snapshot_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["manifest"]["counts"]["annotations"] == 1


def test_export_coco_excludes_golden(client, db) -> None:
    """COCO 导出：默认排除金标准样本（规格 §5.4）。"""
    headers, project, dataset = _bootstrap(client, db)
    cattle = _category(client, headers, project["id"], "cattle")
    keeper = _upload(client, headers, dataset["id"], "keep.png")
    golden = _upload(client, headers, dataset["id"], "golden.png")
    _annotate(db, keeper["id"], cattle["id"])
    _annotate(db, golden["id"], cattle["id"])

    golden_row = db.get(Image, golden["id"])
    golden_row.is_golden = True
    db.commit()

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/export",
        json={"format": "coco", "include_images": False},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        payload = json.loads(archive.read("annotations.json"))
    file_names = {item["file_name"] for item in payload["images"]}
    assert any("keep.png" in name for name in file_names)
    assert all("golden.png" not in name for name in file_names)
    assert len(payload["annotations"]) == 1


def test_export_voc_and_yolo_seg(client, db) -> None:
    """VOC 与 YOLO-Seg 导出结构正确（多边形不静默丢失）。"""
    headers, project, dataset = _bootstrap(client, db)
    cattle = _category(client, headers, project["id"], "cattle")
    image = _upload(client, headers, dataset["id"], "seg.png", width=100, height=80)
    db.add(
        Annotation(
            image_id=image["id"],
            category_id=cattle["id"],
            shape_type="polygon",
            geometry_json=[[0.1, 0.1], [0.6, 0.1], [0.6, 0.7], [0.1, 0.7]],
            source="manual",
        )
    )
    db.commit()

    voc = client.post(
        f"/api/v1/datasets/{dataset['id']}/export",
        json={"format": "voc", "create_snapshot": False},
        headers=headers,
    )
    assert voc.status_code == 200, voc.text
    with zipfile.ZipFile(io.BytesIO(voc.content)) as archive:
        xml_name = next(name for name in archive.namelist() if name.startswith("Annotations/"))
        xml_text = archive.read(xml_name).decode("utf-8")
    assert "<name>cattle</name>" in xml_text
    assert "<xmin>10</xmin>" in xml_text

    seg = client.post(
        f"/api/v1/datasets/{dataset['id']}/export",
        json={"format": "yolo-seg", "include_images": False, "create_snapshot": False},
        headers=headers,
    )
    assert seg.status_code == 200, seg.text
    with zipfile.ZipFile(io.BytesIO(seg.content)) as archive:
        label_name = next(name for name in archive.namelist() if name.startswith("labels/"))
        values = archive.read(label_name).decode("utf-8").split()
    assert values[0] == "0"
    assert len(values) == 9  # 类别 + 4 个顶点 × 2


def test_export_empty_dataset_rejected(client, db) -> None:
    """空数据集导出：400 EXPORT_EMPTY。"""
    headers, project, dataset = _bootstrap(client, db)
    _category(client, headers, project["id"], "cattle")

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/export",
        json={"format": "yolo"},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["code"] == int(ErrorCode.EXPORT_EMPTY)


# ------------------------------------------------------------
# 快照
# ------------------------------------------------------------


def test_snapshot_fingerprint_stable(client, db) -> None:
    """快照：同名内容指纹一致，版本自增，详情可取 manifest。"""
    headers, project, dataset = _bootstrap(client, db)
    cattle = _category(client, headers, project["id"], "cattle")
    image = _upload(client, headers, dataset["id"], "cow.png")
    _annotate(db, image["id"], cattle["id"])

    first = client.post(
        f"/api/v1/datasets/{dataset['id']}/snapshots",
        json={"note": "基线"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/v1/datasets/{dataset['id']}/snapshots",
        json={},
        headers=headers,
    )
    assert second.status_code == 200, second.text

    left, right = first.json()["data"], second.json()["data"]
    assert left["version"] == 1 and right["version"] == 2
    assert left["fingerprint"] == right["fingerprint"]
    assert len(left["fingerprint"]) == 64
    assert left["manifest"]["counts"]["files"] == 1

    detail = client.get(f"/api/v1/snapshots/{left['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["manifest"]["files"][0]["filename"] == "cow.png"


def test_snapshot_not_found(client, db) -> None:
    """不存在的快照：404。"""
    headers, _, _ = _bootstrap(client, db)
    response = client.get("/api/v1/snapshots/999999", headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == int(ErrorCode.SNAPSHOT_NOT_FOUND)


# ------------------------------------------------------------
# 导入
# ------------------------------------------------------------


def test_import_yolo_zip_creates_images_and_annotations(client, db) -> None:
    """YOLO 导入：素材入库 + 类别自动创建 + provenance=import。"""
    headers, _, dataset = _bootstrap(client, db, username="tr.imp1")
    archive = _zip_bytes(
        {
            "classes.txt": b"cattle\nfeeder\n",
            "images/a.png": _png(80, 60),
            "images/b.png": _png(80, 60),
            "labels/a.txt": b"0 0.5 0.5 0.2 0.3\n1 0.3 0.4 0.1 0.1\n",
            "labels/b.txt": b"0 0.6 0.6 0.2 0.2\n",
        }
    )
    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/import/annotations",
        files={"file": ("yolo.zip", archive, "application/zip")},
        data={"format": "yolo", "import_images": "true", "create_missing_categories": "true"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["created_images"] == 2
    assert payload["created_categories"] == 2
    assert payload["annotations"] == 3
    assert payload["skipped"] == 0

    detail = client.get(f"/api/v1/datasets/{dataset['id']}", headers=headers).json()["data"]
    assert detail["file_count"] == 2
    assert detail["annotation_count"] == 3

    rows = (
        db.execute(
            select(Annotation).join(Image, Image.id == Annotation.image_id).where(Image.dataset_id == dataset["id"])
        )
        .scalars()
        .all()
    )
    assert all(row.source == "import" for row in rows)
    assert all(row.provenance_json["source"] == "import" for row in rows)
    assert all(row.provenance_json["format"] == "yolo" for row in rows)
    assert {row.provenance_json["original_path"] for row in rows} == {"labels/a.txt", "labels/b.txt"}


def test_import_coco_with_class_mapping(client, db) -> None:
    """COCO 导入：class_mapping 映射到已有类别，不重复建类。"""
    headers, project, dataset = _bootstrap(client, db, username="tr.imp2")
    _category(client, headers, project["id"], "cattle")
    coco = {
        "images": [{"id": 1, "file_name": "images/x.png", "width": 100, "height": 50}],
        "annotations": [{"id": 1, "image_id": 1, "category_id": 7, "bbox": [10, 10, 40, 20]}],
        "categories": [{"id": 7, "name": "cow"}],
    }
    archive = _zip_bytes(
        {
            "annotations.json": json.dumps(coco).encode("utf-8"),
            "images/x.png": _png(100, 50),
        }
    )
    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/import/annotations",
        files={"file": ("coco.zip", archive, "application/zip")},
        data={
            "format": "coco",
            "import_images": "true",
            "create_missing_categories": "false",
            "class_mapping": json.dumps({"cow": "cattle"}),
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["created_images"] == 1
    assert payload["created_categories"] == 0
    assert payload["annotations"] == 1

    row = _annotations_of(db, dataset["id"])[0]
    assert row.category.name == "cattle"
    assert row.shape_type == "box"
    assert row.geometry_json[0] == 0.3  # (10 + 40/2) / 100


def test_import_labelme_polygon(client, db) -> None:
    """LabelMe 导入：多边形与矩形按原始尺寸归一化。"""
    headers, _, dataset = _bootstrap(client, db, username="tr.imp3")
    labelme = {
        "imagePath": "cow.png",
        "imageWidth": 200,
        "imageHeight": 100,
        "shapes": [
            {
                "label": "cattle",
                "shape_type": "rectangle",
                "points": [[20, 10], [120, 60]],
            },
            {
                "label": "feeder",
                "shape_type": "polygon",
                "points": [[0, 0], [100, 0], [100, 50]],
            },
        ],
    }
    archive = _zip_bytes(
        {
            "cow.png": _png(200, 100),
            "cow.json": json.dumps(labelme).encode("utf-8"),
        }
    )
    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/import/annotations",
        files={"file": ("labelme.zip", archive, "application/zip")},
        data={"format": "labelme"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["created_images"] == 1
    assert payload["annotations"] == 2

    rows = _annotations_of(db, dataset["id"])
    shapes = {row.shape_type for row in rows}
    assert shapes == {"box", "polygon"}


# ------------------------------------------------------------
# 权限
# ------------------------------------------------------------


def test_transfer_requires_membership(client, db) -> None:
    """非项目成员：导出/快照/导入一律 403。"""
    headers, project, dataset = _bootstrap(client, db, username="tr.owner")
    create_user(db, username="tr.outsider", role_codes=("ANNOTATOR",))
    outsider = login_headers(client, "tr.outsider")

    export = client.post(
        f"/api/v1/datasets/{dataset['id']}/export",
        json={"format": "yolo"},
        headers=outsider,
    )
    assert export.status_code == 403
    assert export.json()["code"] == int(ErrorCode.NOT_PROJECT_MEMBER)

    snapshot = client.post(
        f"/api/v1/datasets/{dataset['id']}/snapshots",
        json={},
        headers=outsider,
    )
    assert snapshot.status_code == 403

    upload = client.post(
        f"/api/v1/datasets/{dataset['id']}/import/annotations",
        files={"file": ("x.zip", _zip_bytes({"classes.txt": b"a\n"}), "application/zip")},
        data={"format": "yolo"},
        headers=outsider,
    )
    assert upload.status_code == 403
