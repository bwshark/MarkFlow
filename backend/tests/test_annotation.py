"""标注读写 / 审核流转 / NMS / diff 测试（规格 F-P0-05 / F-P0-11 / F-P0-14）。"""

from __future__ import annotations

import io

from PIL import Image as PILImage

from app.core.errors import ErrorCode
from tests.conftest import create_user, login_headers


def _png(width: int = 100, height: int = 80) -> bytes:
    """生成真实 PNG。"""
    buffer = io.BytesIO()
    PILImage.new("RGB", (width, height), (40, 80, 120)).save(buffer, format="PNG")
    return buffer.getvalue()


def _bootstrap(client, db, username: str = "ann.u1"):
    """建用户 → 项目 → 类别 → 数据集 → 图片，返回 (headers, project, dataset, category, image)。"""
    create_user(db, username=username, role_codes=("ANNOTATOR", "REVIEWER"))
    headers = login_headers(client, username)
    project = client.post(
        "/api/v1/projects",
        json={"name": "牛只检测", "task_type": "detection"},
        headers=headers,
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
    image = client.post(
        f"/api/v1/datasets/{dataset['id']}/files",
        files={"file": ("cow.png", _png(), "image/png")},
        headers=headers,
    ).json()["data"]["image"]
    return headers, project, dataset, category, image


def _box(xc: float = 0.5, yc: float = 0.5, w: float = 0.3, h: float = 0.3) -> list[float]:
    """构造归一化框。"""
    return [xc, yc, w, h]


def _payload(annotation_id: int | None, category_id: int, box: list[float]) -> dict:
    """构造保存请求体（单条标注）。"""
    item: dict = {"category_id": category_id, "geometry": box}
    if annotation_id is not None:
        item["id"] = annotation_id
    return {"annotations": [item]}


# ------------------------------------------------------------
# 读写 + 留痕
# ------------------------------------------------------------


def test_save_annotation_creates_version_and_diff(client, db) -> None:
    """保存标注：版本 +1，diff 记录 added/modified/removed。"""
    headers, _, _, category, image = _bootstrap(client, db)

    first = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["image"]["annotation_version"] == 1
    assert data["image"]["annotation_status"] == "unannotated"
    assert len(data["annotations"]) == 1
    assert data["annotations"][0]["source"] == "manual"
    assert len(data["history"]) == 1
    assert data["history"][0]["action"] == "modify"
    assert len(data["history"][0]["diff"]["added"]) == 1

    annotation_id = data["annotations"][0]["id"]

    second = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={
            "annotations": [
                {"id": annotation_id, "category_id": category["id"], "geometry": _box(0.4, 0.4, 0.2, 0.2)},
                {"category_id": category["id"], "geometry": _box(0.7, 0.7, 0.15, 0.15)},
            ],
            "comment": "补一个框",
        },
        headers=headers,
    ).json()["data"]
    assert second["image"]["annotation_version"] == 2
    assert len(second["annotations"]) == 2
    latest = second["history"][-1]["diff"]
    assert len(latest["added"]) == 1
    assert len(latest["modified"]) == 1
    assert latest["comment"] == "补一个框"

    third = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json=_payload(annotation_id, category["id"], _box(0.4, 0.4, 0.2, 0.2)),
        headers=headers,
    ).json()["data"]
    assert third["image"]["annotation_version"] == 3
    assert len(third["annotations"]) == 1
    assert len(third["history"][-1]["diff"]["removed"]) == 1

    diff = client.get(
        f"/api/v1/images/{image['id']}/diff",
        params={"to_v": 3},
        headers=headers,
    )
    assert diff.status_code == 200, diff.text
    payload = diff.json()["data"]
    assert payload["to_version"] == 3
    assert len(payload["removed"]) == 1


def test_save_rejects_foreign_annotation_id(client, db) -> None:
    """跨图标注 ID：400 校验失败（防止越权改写他人标注）。"""
    headers, _, dataset, category, image = _bootstrap(client, db, username="ann.u2")
    other = client.post(
        f"/api/v1/datasets/{dataset['id']}/files",
        files={"file": ("other.png", _png(), "image/png")},
        headers=headers,
    ).json()["data"]["image"]

    saved = client.put(
        f"/api/v1/images/{other['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    ).json()["data"]

    response = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={
            "annotations": [
                {"id": saved["annotations"][0]["id"], "category_id": category["id"], "geometry": _box()}
            ]
        },
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["code"] == int(ErrorCode.VALIDATION_ERROR)


# ------------------------------------------------------------
# NMS
# ------------------------------------------------------------


def test_nms_suppresses_overlapping_boxes(client, db) -> None:
    """NMS：同类高度重叠时仅保留高分框，并写留痕。"""
    headers, _, _, category, image = _bootstrap(client, db, username="ann.u3")
    client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={
            "annotations": [
                {"category_id": category["id"], "geometry": _box(0.5, 0.5, 0.4, 0.4), "confidence": 0.9},
                {"category_id": category["id"], "geometry": _box(0.52, 0.52, 0.4, 0.4), "confidence": 0.4},
            ]
        },
        headers=headers,
    )

    response = client.post(
        f"/api/v1/images/{image['id']}/nms",
        json={"iou_threshold": 0.5},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["removed"] == 1
    assert payload["kept"] == 1

    bundle = client.get(f"/api/v1/images/{image['id']}/annotations", headers=headers).json()["data"]
    assert len(bundle["annotations"]) == 1
    assert bundle["annotations"][0]["confidence"] == 0.9
    assert bundle["history"][-1]["diff"]["removed"]


# ------------------------------------------------------------
# 审核流转
# ------------------------------------------------------------


def test_submit_and_review_flow(client, db) -> None:
    """提交 → 通过：状态机与留痕动作正确；重复审核 409。"""
    headers, project, _, category, image = _bootstrap(client, db, username="ann.u4")
    client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    )

    submit = client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)
    assert submit.status_code == 200, submit.text
    assert submit.json()["data"]["annotation_status"] == "pending_review"

    again = client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)
    assert again.status_code == 409
    assert again.json()["code"] == int(ErrorCode.REVIEW_STATUS_CONFLICT)

    queue = client.get(
        f"/api/v1/projects/{project['id']}/review/queue",
        headers=headers,
    )
    assert queue.status_code == 200, queue.text
    assert queue.json()["data"]["total"] == 1
    assert queue.json()["data"]["items"][0]["image_id"] == image["id"]

    review = client.post(
        f"/api/v1/images/{image['id']}/review",
        json={"action": "pass"},
        headers=headers,
    )
    assert review.status_code == 200, review.text
    assert review.json()["data"]["annotation_status"] == "approved"

    bundle = client.get(f"/api/v1/images/{image['id']}/annotations", headers=headers).json()["data"]
    actions = [item["action"] for item in bundle["history"]]
    assert actions == ["modify", "submit", "review_pass"]


def test_reject_requires_reason_and_resets_on_edit(client, db) -> None:
    """驳回必填原因；通过后再修改回落到 unannotated（强制重新审核）。"""
    headers, _, _, category, image = _bootstrap(client, db, username="ann.u5")
    saved = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    ).json()["data"]
    client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)

    reject = client.post(
        f"/api/v1/images/{image['id']}/review",
        json={"action": "reject"},
        headers=headers,
    )
    assert reject.status_code == 400
    assert reject.json()["code"] == int(ErrorCode.REJECT_REASON_REQUIRED)

    rejected = client.post(
        f"/api/v1/images/{image['id']}/review",
        json={"action": "reject", "reason": "框偏移，需重画"},
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["annotation_status"] == "rejected"

    annotation_id = saved["annotations"][0]["id"]
    edited = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json=_payload(annotation_id, category["id"], _box(0.45, 0.45, 0.2, 0.2)),
        headers=headers,
    ).json()["data"]
    assert edited["image"]["annotation_status"] == "unannotated"

    client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)
    passed = client.post(
        f"/api/v1/images/{image['id']}/review",
        json={"action": "pass"},
        headers=headers,
    ).json()["data"]
    assert passed["annotation_status"] == "approved"

    # 通过后再改 → 回落 unannotated
    client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json=_payload(annotation_id, category["id"], _box(0.5, 0.5, 0.25, 0.25)),
        headers=headers,
    )
    final = client.get(f"/api/v1/images/{image['id']}/annotations", headers=headers).json()["data"]
    assert final["image"]["annotation_status"] == "unannotated"


def test_diff_survives_submit_and_review(client, db) -> None:
    """提交/审核留痕不影响 diff：仍回溯到最近一次实质内容变更。"""
    headers, _, _, category, image = _bootstrap(client, db, username="ann.u9")
    saved = client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    ).json()["data"]
    client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={
            "annotations": [
                {
                    "id": saved["annotations"][0]["id"],
                    "category_id": category["id"],
                    "geometry": _box(0.3, 0.3, 0.2, 0.2),
                },
                {"category_id": category["id"], "geometry": _box(0.8, 0.8, 0.1, 0.1)},
            ]
        },
        headers=headers,
    )
    client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)
    client.post(f"/api/v1/images/{image['id']}/review", json={"action": "pass"}, headers=headers)

    # 提交 / 审核记录在同版本号下 id 更大，朴素取"最近一条"会得到空 diff
    response = client.get(f"/api/v1/images/{image['id']}/diff", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["to_version"] == 2
    assert len(payload["added"]) == 1
    assert len(payload["modified"]) == 1
    assert payload["removed"] == []


def test_review_keeps_operator_note(client, db) -> None:
    """审核备注落库：通过时写入 diff.comment，驳回时另写 reject_reason。"""
    headers, _, _, category, image = _bootstrap(client, db, username="ann.u10")
    client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    )
    client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)
    client.post(
        f"/api/v1/images/{image['id']}/review",
        json={"action": "pass", "reason": "边界清晰，抽样复核无异议"},
        headers=headers,
    )

    bundle = client.get(f"/api/v1/images/{image['id']}/annotations", headers=headers).json()["data"]
    latest = bundle["history"][-1]
    assert latest["action"] == "review_pass"
    assert latest["diff"]["comment"] == "边界清晰，抽样复核无异议"
    assert latest["reject_reason"] is None


def test_submit_empty_annotations_rejected(client, db) -> None:
    """空标注不可提交审核：409。"""
    headers, _, _, _, image = _bootstrap(client, db, username="ann.u6")
    response = client.post(f"/api/v1/images/{image['id']}/submit", headers=headers)
    assert response.status_code == 409
    assert response.json()["code"] == int(ErrorCode.REVIEW_STATUS_CONFLICT)


# ------------------------------------------------------------
# 血缘与权限
# ------------------------------------------------------------


def test_provenance_aggregates_sources(client, db) -> None:
    """血缘查询：图片级 + 标签级来源/置信度/历史计数。"""
    headers, _, _, category, image = _bootstrap(client, db, username="ann.u7")
    client.put(
        f"/api/v1/images/{image['id']}/annotations",
        json={"annotations": [{"category_id": category["id"], "geometry": _box()}]},
        headers=headers,
    )

    response = client.get(f"/api/v1/images/{image['id']}/provenance", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["filename"] == "cow.png"
    assert payload["history_count"] >= 1
    assert payload["annotations"][0]["source"] == "manual"


def test_annotation_requires_membership(client, db) -> None:
    """非项目成员：读标注 403。"""
    headers, _, _, _, image = _bootstrap(client, db, username="ann.owner")
    create_user(db, username="ann.outsider", role_codes=("ANNOTATOR",))
    outsider = login_headers(client, "ann.outsider")

    response = client.get(f"/api/v1/images/{image['id']}/annotations", headers=outsider)
    assert response.status_code == 403
    assert response.json()["code"] == int(ErrorCode.NOT_PROJECT_MEMBER)


def test_unknown_image_returns_404(client, db) -> None:
    """不存在的图片：404 IMAGE_NOT_FOUND。"""
    headers, _, _, _, _ = _bootstrap(client, db, username="ann.u8")
    response = client.get("/api/v1/images/999999/annotations", headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == int(ErrorCode.IMAGE_NOT_FOUND)
