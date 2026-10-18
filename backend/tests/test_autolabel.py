"""自动标注 / SAM 精修测试（规格 F-P0-03 / F-P0-04 / F-P0-14）。"""

from __future__ import annotations

import io

from PIL import Image as PILImage
from sqlalchemy import select

from app.core.errors import ErrorCode
from app.models.annotation import Annotation
from app.models.dataset import Image
from tests.conftest import create_user, login_headers


def _png(width: int = 96, height: int = 72) -> bytes:
    """生成真实 PNG（Pillow 可解码，供尺寸与检测使用）。"""
    buffer = io.BytesIO()
    PILImage.new("RGB", (width, height), (30, 60, 90)).save(buffer, format="PNG")
    return buffer.getvalue()


def _bootstrap(client, db, username: str = "m2.u1", with_categories: bool = True):
    """建用户 → 项目 → 类别 → 数据集，返回 (headers, project, dataset, categories)。"""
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

    categories: dict[str, dict] = {}
    if with_categories:
        for name in ("cattle", "feeder"):
            response = client.post(
                "/api/v1/categories",
                json={"project_id": project["id"], "name": name},
                headers=headers,
            )
            assert response.status_code == 200, response.text
            categories[name] = response.json()["data"]
    return headers, project, dataset, categories


def _annotations_of(db, dataset_id: int) -> list[Annotation]:
    """数据集下全部标注。"""
    return list(
        db.execute(
            select(Annotation)
            .join(Image, Image.id == Annotation.image_id)
            .where(Image.dataset_id == dataset_id)
        )
        .scalars()
        .all()
    )


def _upload(client, headers, dataset_id: int, name: str, width: int = 96, height: int = 72) -> dict:
    """上传一张图片。"""
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/files",
        files={"file": (name, _png(width, height), "image/png")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["image"]


# ------------------------------------------------------------
# 自动标注
# ------------------------------------------------------------


def test_auto_annotate_writes_confidence_and_provenance(client, db) -> None:
    """自动标注：每图每类产出一框，写入置信度与引擎血缘，状态置 auto_generated。"""
    headers, _, dataset, categories = _bootstrap(client, db)
    first = _upload(client, headers, dataset["id"], "cow_a.png")
    _upload(client, headers, dataset["id"], "cow_b.png")

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={
            "engine": "stub",
            "ontology": {"cattle": "cattle", "feeder": "feeder"},
            "conf_threshold": 0.0,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["engine"] == "stub"
    assert payload["engine_mode"] == "stub"
    assert payload["images_total"] == 2
    assert payload["images_processed"] == 2
    assert payload["annotations_created"] == 4  # 2 图 × 2 类

    rows = _annotations_of(db, dataset["id"])
    assert len(rows) == 4
    assert {row.source for row in rows} == {"vlm_rex"}
    assert all(row.confidence is not None and row.confidence > 0 for row in rows)
    assert all(row.provenance_json["engine"] == "stub" for row in rows)
    assert all(row.provenance_json["params"]["imgsz"] > 0 for row in rows)
    assert all(row.shape_type == "box" and len(row.geometry_json) == 4 for row in rows)

    detail = client.get(f"/api/v1/images/{first['id']}/annotations", headers=headers).json()["data"]
    assert detail["image"]["annotation_status"] == "auto_generated"
    assert detail["image"]["annotation_version"] == 1
    assert len(detail["annotations"]) == 2
    assert {item["category_name"] for item in detail["annotations"]} == {"cattle", "feeder"}

    dataset_out = client.get(f"/api/v1/datasets/{dataset['id']}", headers=headers).json()["data"]
    assert dataset_out["annotation_count"] == 4


def test_auto_annotate_excludes_golden_and_skips_annotated(client, db) -> None:
    """自动标注默认排除金标准样本，且不覆盖已有标注。"""
    headers, _, dataset, _ = _bootstrap(client, db, username="m2.u2")
    keep = _upload(client, headers, dataset["id"], "keep.png")
    golden = _upload(client, headers, dataset["id"], "golden.png")

    golden_row = db.get(Image, golden["id"])
    golden_row.is_golden = True
    db.commit()

    first = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0},
        headers=headers,
    ).json()["data"]
    assert first["images_total"] == 1
    assert first["images_processed"] == 1
    assert first["annotations_created"] == 2

    second = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0},
        headers=headers,
    ).json()["data"]
    assert second["images_processed"] == 0
    assert second["annotations_created"] == 0

    count = len(
        db.execute(select(Annotation).where(Annotation.image_id == keep["id"])).scalars().all()
    )
    assert count == 2


def test_auto_annotate_dry_run_does_not_write(client, db) -> None:
    """预跑（dry_run）：返回每图框数与平均置信度，但不写标注、不改图片状态。"""
    headers, _, dataset, categories = _bootstrap(client, db, username="m2.u5")
    first = _upload(client, headers, dataset["id"], "preview_a.png")
    _upload(client, headers, dataset["id"], "preview_b.png")

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0, "dry_run": True},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["dry_run"] is True
    assert payload["images_processed"] == 2
    assert payload["annotations_created"] == 0
    assert payload["annotations_removed"] == 0
    assert len(payload["preview"]) == 2
    assert {item["boxes"] for item in payload["preview"]} == {len(categories)}
    assert all(0.0 < item["avg_confidence"] <= 1.0 for item in payload["preview"])

    # 关键：库内零写入，图片状态仍为未标注
    assert _annotations_of(db, dataset["id"]) == []
    db.expire_all()
    assert db.get(Image, first["id"]).annotation_status == "unannotated"
    assert db.get(Image, first["id"]).annotation_version == 0


def test_auto_annotate_dry_run_keeps_existing_annotations(client, db) -> None:
    """预跑叠加 overwrite=true 时也不得清空既有标注（预跑必须零副作用）。"""
    headers, _, dataset, _ = _bootstrap(client, db, username="m2.u6")
    image = _upload(client, headers, dataset["id"], "kept.png")

    client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0},
        headers=headers,
    )
    before = len(_annotations_of(db, dataset["id"]))
    assert before > 0

    payload = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0, "overwrite": True, "dry_run": True},
        headers=headers,
    ).json()["data"]
    assert payload["annotations_removed"] == 0
    assert len(_annotations_of(db, dataset["id"])) == before
    db.expire_all()
    assert db.get(Image, image["id"]).annotation_status == "auto_generated"


def test_auto_annotate_rejects_unknown_ontology(client, db) -> None:
    """ontology 含未定义类别：400 ONTOLOGY_CATEGORY_MISSING。"""
    headers, _, dataset, _ = _bootstrap(client, db, username="m2.u3")
    _upload(client, headers, dataset["id"], "cow.png")

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "ontology": {"sheep": "sheep"}},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["code"] == int(ErrorCode.ONTOLOGY_CATEGORY_MISSING)


def test_auto_annotate_real_engine_unavailable(client, db) -> None:
    """真实引擎缺依赖/权重：503（不静默降级）。"""
    headers, _, dataset, _ = _bootstrap(client, db, username="m2.u4")
    _upload(client, headers, dataset["id"], "cow.png")

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "rex_omni", "conf_threshold": 0.0},
        headers=headers,
    )
    assert response.status_code == 503
    assert response.json()["code"] in (
        int(ErrorCode.ENGINE_UNAVAILABLE),
        int(ErrorCode.MODEL_LOAD_OOM),
    )


# ------------------------------------------------------------
# SAM 精修
# ------------------------------------------------------------


def test_sam_mask_refines_box_to_polygon(client, db) -> None:
    """SAM 精修：框升级为多边形，source=sam21 且血缘流水含 detect → mask 两段。"""
    headers, _, dataset, _ = _bootstrap(client, db, username="m2.u5")
    image = _upload(client, headers, dataset["id"], "cow.png", 120, 90)

    client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0},
        headers=headers,
    )
    bundle = client.get(f"/api/v1/images/{image['id']}/annotations", headers=headers).json()["data"]
    target = bundle["annotations"][0]

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/sam-mask",
        json={"image_id": image["id"], "annotation_ids": [target["id"]]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["refined"] == 1
    assert payload["skipped"] == 0
    assert payload["polygons"][0]["points"] >= 3

    row = db.get(Annotation, target["id"])
    assert row.shape_type == "polygon"
    assert row.source == "sam21"
    assert len(row.geometry_json) >= 3
    stages = [stage["stage"] for stage in row.provenance_json["pipeline"]]
    assert stages == ["detect", "mask"]

    detail = client.get(f"/api/v1/images/{image['id']}/annotations", headers=headers).json()["data"]
    assert detail["image"]["annotation_version"] == 2
    assert detail["history"][-1]["action"] == "modify"
    assert len(detail["history"][-1]["diff"]["modified"]) == 1


def test_sam_mask_rejects_foreign_annotation(client, db) -> None:
    """跨图精修：404 ANNOTATION_NOT_FOUND。"""
    headers, _, dataset, _ = _bootstrap(client, db, username="m2.u6")
    first = _upload(client, headers, dataset["id"], "a.png")
    second = _upload(client, headers, dataset["id"], "b.png")

    client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/auto",
        json={"engine": "stub", "conf_threshold": 0.0},
        headers=headers,
    )
    other = client.get(f"/api/v1/images/{second['id']}/annotations", headers=headers).json()["data"]

    response = client.post(
        f"/api/v1/datasets/{dataset['id']}/annotate/sam-mask",
        json={"image_id": first["id"], "annotation_ids": [other["annotations"][0]["id"]]},
        headers=headers,
    )
    assert response.status_code == 404
    assert response.json()["code"] == int(ErrorCode.ANNOTATION_NOT_FOUND)
