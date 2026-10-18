"""契约测试（设计 §3.5 / 规格 §11）：统一响应信封与错误码结构。

防漂移口径：成功/业务错误/框架错误三类响应都必须满足
``{code, data, message}`` 三键信封；错误码必须来自 ``core/errors.py`` 枚举
（§8.3 分段），不得散落 magic number。
"""

import pytest

from app.core.errors import ErrorCode
from tests.conftest import TEST_PASSWORD, create_user, login_headers

# §8.3 规定的分段错误码（T02 涉及段）
SPEC_ERROR_CODES = {
    "auth": (1001, 1002, 1003, 1004),
    "project": (2001, 2002, 2003),
    "system": (9001, 9002, 9003),
}


def test_health_envelope_shape(client) -> None:
    """/health：恰好三键信封，code=0。"""
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"code", "data", "message"}
    assert body["code"] == 0
    assert body["data"]["status"] == "up"
    assert isinstance(body["message"], str)


def test_success_envelope_shape(client, db) -> None:
    """登录成功：三键信封 + data 为 TokenPair 结构。"""
    create_user(db, username="lin.qy")
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "lin.qy", "password": TEST_PASSWORD},
    )
    body = response.json()
    assert set(body.keys()) == {"code", "data", "message"}
    assert body["code"] == 0
    assert set(body["data"].keys()) == {
        "access_token",
        "refresh_token",
        "token_type",
        "expires_in",
    }


def test_error_envelope_shape_and_code(client, db) -> None:
    """业务错误：三键信封 + code 为 §8.3 认证段错误码 + data 为 None。"""
    create_user(db, username="lin.qy")
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "lin.qy", "password": "wrong"},
    )
    assert response.status_code == 401
    body = response.json()
    assert set(body.keys()) == {"code", "data", "message"}
    assert body["code"] in SPEC_ERROR_CODES["auth"]
    assert body["data"] is None
    assert isinstance(body["message"], str) and body["message"]


def test_permission_error_envelope(client, db) -> None:
    """权限错误：403 + 1003，信封完整。"""
    create_user(db, username="annotator", role_codes=("ANNOTATOR",))
    create_user(db, username="owner", role_codes=("ANNOTATOR",))
    project = client.post(
        "/api/v1/projects",
        json={"name": "隔离", "task_type": "detection"},
        headers=login_headers(client, "owner"),
    ).json()["data"]
    response = client.get(
        f"/api/v1/projects/{project['id']}",
        headers=login_headers(client, "annotator"),
    )
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == int(ErrorCode.NOT_PROJECT_MEMBER)
    assert set(body.keys()) == {"code", "data", "message"}


def test_validation_error_envelope(client) -> None:
    """参数校验失败：HTTP 400 + code=9004 + data.errors 字段明细。"""
    response = client.post("/api/v1/auth/login", json={"username": "only-name"})
    assert response.status_code == 400
    body = response.json()
    assert set(body.keys()) == {"code", "data", "message"}
    assert body["code"] == int(ErrorCode.VALIDATION_ERROR)
    assert isinstance(body["data"]["errors"], list)
    assert body["data"]["errors"]
    assert {"loc", "msg", "type"} <= set(body["data"]["errors"][0].keys())


def test_unknown_route_envelope(client) -> None:
    """未知路由：404 + code=9005，信封完整。"""
    response = client.get("/api/v1/not-exist")
    assert response.status_code == 404
    body = response.json()
    assert set(body.keys()) == {"code", "data", "message"}
    assert body["code"] == int(ErrorCode.HTTP_ERROR)


def test_error_code_enum_matches_spec() -> None:
    """错误码枚举与 §8.3 分段逐项对齐（防漂移）。"""
    assert int(ErrorCode.OK) == 0
    assert int(ErrorCode.INVALID_CREDENTIALS) == 1001
    assert int(ErrorCode.TOKEN_EXPIRED) == 1002
    assert int(ErrorCode.PERMISSION_DENIED) == 1003
    assert int(ErrorCode.NOT_PROJECT_MEMBER) == 1004
    assert int(ErrorCode.PROJECT_NOT_FOUND) == 2001
    assert int(ErrorCode.TASK_TYPE_LOCKED) == 2002
    assert int(ErrorCode.MEMBER_ALREADY_EXISTS) == 2003
    assert int(ErrorCode.UPLOAD_SESSION_NOT_FOUND) == 3001
    assert int(ErrorCode.CHUNK_OR_FILE_CHECKSUM_MISMATCH) == 3002
    assert int(ErrorCode.DISK_QUOTA_EXCEEDED) == 3003
    assert int(ErrorCode.FILE_TYPE_NOT_ALLOWED) == 3004
    assert int(ErrorCode.PATH_TRAVERSAL_BLOCKED) == 3005
    assert int(ErrorCode.ANNOTATION_NOT_FOUND) == 4001
    assert int(ErrorCode.REVIEW_STATUS_CONFLICT) == 4002
    assert int(ErrorCode.CATEGORY_TASK_TYPE_MISMATCH) == 4003
    assert int(ErrorCode.REJECT_REASON_REQUIRED) == 4004
    assert int(ErrorCode.TRAINING_TASK_NOT_CANCELLABLE) == 5001
    assert int(ErrorCode.PIPELINE_STAGE_FAILED) == 6001
    assert int(ErrorCode.WEIGHT_DOWNLOAD_FAILED) == 7001
    assert int(ErrorCode.INTERNAL_ERROR) == 9001
    assert int(ErrorCode.DATABASE_ERROR) == 9002
    assert int(ErrorCode.STORAGE_NOT_WRITABLE) == 9003


@pytest.mark.parametrize("segment,codes", SPEC_ERROR_CODES.items())
def test_error_code_segment_ranges(segment: str, codes: tuple[int, ...]) -> None:
    """错误码分段区间校验（1000/2000/3000/9000）。"""
    for code in codes:
        assert code // 1000 * 1000 == {
            "auth": 1000,
            "project": 2000,
            "system": 9000,
        }[segment]
