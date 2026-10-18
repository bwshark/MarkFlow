"""统一错误码与异常体系（设计文档 §8.3）。

响应统一为 ``{code, data, message}``：``code=0`` 成功；业务错误为 4 位数字，
按模块分段（1000 认证授权 / 2000 项目 / 3000 数据集上传 / 4000 标注审核 /
5000 训练 / 6000 流水线 / 7000 推理权重 / 9000 系统）。

HTTP 状态映射：400（参数/校验）/ 401（认证）/ 403（权限/隔离）/ 404 /
409（状态冲突）/ 413（超配额/超大）/ 500 / 503（显存协调中）。
"""

from enum import IntEnum
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorCode(IntEnum):
    """业务错误码枚举（值即响应 ``code`` 字段）。"""

    OK = 0

    # 1000 认证授权
    INVALID_CREDENTIALS = 1001
    TOKEN_EXPIRED = 1002
    PERMISSION_DENIED = 1003
    NOT_PROJECT_MEMBER = 1004
    USER_NOT_FOUND = 1005
    USERNAME_ALREADY_EXISTS = 1006

    # 2000 项目
    PROJECT_NOT_FOUND = 2001
    TASK_TYPE_LOCKED = 2002
    MEMBER_ALREADY_EXISTS = 2003
    PROJECT_MEMBER_NOT_FOUND = 2004

    # 3000 数据集/上传
    UPLOAD_SESSION_NOT_FOUND = 3001
    CHUNK_OR_FILE_CHECKSUM_MISMATCH = 3002
    DISK_QUOTA_EXCEEDED = 3003
    FILE_TYPE_NOT_ALLOWED = 3004
    PATH_TRAVERSAL_BLOCKED = 3005
    DATASET_NOT_FOUND = 3006
    # T03 导出入
    SNAPSHOT_NOT_FOUND = 3010
    EXPORT_EMPTY = 3011
    IMPORT_ARCHIVE_INVALID = 3012
    IMPORT_FORMAT_UNSUPPORTED = 3013

    # 4000 标注审核（含类别字典域）
    ANNOTATION_NOT_FOUND = 4001
    REVIEW_STATUS_CONFLICT = 4002
    CATEGORY_TASK_TYPE_MISMATCH = 4003
    REJECT_REASON_REQUIRED = 4004
    CATEGORY_ALREADY_EXISTS = 4005
    CATEGORY_NOT_FOUND = 4006
    # M2 标注
    IMAGE_NOT_FOUND = 4007
    ONTOLOGY_CATEGORY_MISSING = 4008

    # 5000 训练
    TRAINING_TASK_NOT_CANCELLABLE = 5001
    DEVICE_UNAVAILABLE = 5002
    GPU_EXCLUSIVE_BUSY = 5003
    TRAINING_PROCESS_ABNORMAL_EXIT = 5004

    # 6000 流水线
    PIPELINE_STAGE_FAILED = 6001
    PIPELINE_CONFIG_LOCKED = 6002
    PIPELINE_DEPENDENCY_NOT_READY = 6003

    # 7000 推理/权重
    WEIGHT_DOWNLOAD_FAILED = 7001
    WEIGHT_FINGERPRINT_MISMATCH = 7002
    MODEL_LOAD_OOM = 7003
    # M2 推理
    ENGINE_UNAVAILABLE = 7004
    INFERENCE_FAILED = 7005

    # 9000 系统
    INTERNAL_ERROR = 9001
    DATABASE_ERROR = 9002
    STORAGE_NOT_WRITABLE = 9003
    # T02 新增：框架层错误统一入信封（§8.3「HTTP 映射：400（参数/校验）」）
    VALIDATION_ERROR = 9004
    HTTP_ERROR = 9005


# HTTP 状态映射（§8.3 表格口径）
_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_CREDENTIALS: 401,
    ErrorCode.TOKEN_EXPIRED: 401,
    ErrorCode.PERMISSION_DENIED: 403,
    ErrorCode.NOT_PROJECT_MEMBER: 403,
    ErrorCode.USER_NOT_FOUND: 404,
    ErrorCode.USERNAME_ALREADY_EXISTS: 409,
    ErrorCode.PROJECT_NOT_FOUND: 404,
    ErrorCode.TASK_TYPE_LOCKED: 409,
    ErrorCode.MEMBER_ALREADY_EXISTS: 409,
    ErrorCode.PROJECT_MEMBER_NOT_FOUND: 404,
    ErrorCode.UPLOAD_SESSION_NOT_FOUND: 404,
    ErrorCode.CHUNK_OR_FILE_CHECKSUM_MISMATCH: 400,
    ErrorCode.DISK_QUOTA_EXCEEDED: 413,
    ErrorCode.FILE_TYPE_NOT_ALLOWED: 400,
    ErrorCode.PATH_TRAVERSAL_BLOCKED: 400,
    ErrorCode.DATASET_NOT_FOUND: 404,
    ErrorCode.SNAPSHOT_NOT_FOUND: 404,
    ErrorCode.EXPORT_EMPTY: 400,
    ErrorCode.IMPORT_ARCHIVE_INVALID: 400,
    ErrorCode.IMPORT_FORMAT_UNSUPPORTED: 400,
    ErrorCode.ANNOTATION_NOT_FOUND: 404,
    ErrorCode.REVIEW_STATUS_CONFLICT: 409,
    ErrorCode.CATEGORY_TASK_TYPE_MISMATCH: 400,
    ErrorCode.REJECT_REASON_REQUIRED: 400,
    ErrorCode.CATEGORY_ALREADY_EXISTS: 409,
    ErrorCode.CATEGORY_NOT_FOUND: 404,
    ErrorCode.IMAGE_NOT_FOUND: 404,
    ErrorCode.ONTOLOGY_CATEGORY_MISSING: 400,
    ErrorCode.TRAINING_TASK_NOT_CANCELLABLE: 409,
    ErrorCode.DEVICE_UNAVAILABLE: 503,
    ErrorCode.GPU_EXCLUSIVE_BUSY: 503,
    ErrorCode.TRAINING_PROCESS_ABNORMAL_EXIT: 500,
    ErrorCode.PIPELINE_STAGE_FAILED: 500,
    ErrorCode.PIPELINE_CONFIG_LOCKED: 409,
    ErrorCode.PIPELINE_DEPENDENCY_NOT_READY: 409,
    ErrorCode.WEIGHT_DOWNLOAD_FAILED: 500,
    ErrorCode.WEIGHT_FINGERPRINT_MISMATCH: 500,
    ErrorCode.MODEL_LOAD_OOM: 503,
    ErrorCode.ENGINE_UNAVAILABLE: 503,
    ErrorCode.INFERENCE_FAILED: 500,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.DATABASE_ERROR: 500,
    ErrorCode.STORAGE_NOT_WRITABLE: 500,
    ErrorCode.VALIDATION_ERROR: 400,
    # HTTP_ERROR 不查表：处理器直接用原 HTTP 状态
}

# 默认消息（中文；前端可依 code 自行本地化）
_DEFAULT_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.INVALID_CREDENTIALS: "用户名或密码错误",
    ErrorCode.TOKEN_EXPIRED: "登录已过期，请重新登录",
    ErrorCode.PERMISSION_DENIED: "无权限执行该操作",
    ErrorCode.NOT_PROJECT_MEMBER: "非项目成员，禁止访问",
    ErrorCode.USER_NOT_FOUND: "用户不存在",
    ErrorCode.USERNAME_ALREADY_EXISTS: "用户名已存在",
    ErrorCode.PROJECT_NOT_FOUND: "项目不存在",
    ErrorCode.TASK_TYPE_LOCKED: "任务类型创建后不可修改",
    ErrorCode.MEMBER_ALREADY_EXISTS: "成员已存在",
    ErrorCode.PROJECT_MEMBER_NOT_FOUND: "项目成员不存在",
    ErrorCode.UPLOAD_SESSION_NOT_FOUND: "上传会话不存在或已过期",
    ErrorCode.CHUNK_OR_FILE_CHECKSUM_MISMATCH: "分片或整体校验失败，请重传",
    ErrorCode.DISK_QUOTA_EXCEEDED: "超出磁盘配额",
    ErrorCode.FILE_TYPE_NOT_ALLOWED: "文件类型不在白名单",
    ErrorCode.PATH_TRAVERSAL_BLOCKED: "检测到路径穿越，已拦截",
    ErrorCode.DATASET_NOT_FOUND: "数据集不存在",
    ErrorCode.SNAPSHOT_NOT_FOUND: "数据集快照不存在",
    ErrorCode.EXPORT_EMPTY: "数据集无可导出样本",
    ErrorCode.IMPORT_ARCHIVE_INVALID: "导入包无效或解压失败",
    ErrorCode.IMPORT_FORMAT_UNSUPPORTED: "导入格式不受支持",
    ErrorCode.ANNOTATION_NOT_FOUND: "标注不存在",
    ErrorCode.REVIEW_STATUS_CONFLICT: "审核状态冲突（如重复提交）",
    ErrorCode.CATEGORY_TASK_TYPE_MISMATCH: "类别与任务类型不匹配",
    ErrorCode.REJECT_REASON_REQUIRED: "驳回原因必填",
    ErrorCode.CATEGORY_ALREADY_EXISTS: "同项目下类别名已存在",
    ErrorCode.CATEGORY_NOT_FOUND: "类别不存在",
    ErrorCode.IMAGE_NOT_FOUND: "图片不存在",
    ErrorCode.ONTOLOGY_CATEGORY_MISSING: "ontology 中的类别不在项目类别字典内",
    ErrorCode.TRAINING_TASK_NOT_CANCELLABLE: "任务已终态，不可取消",
    ErrorCode.DEVICE_UNAVAILABLE: "训练设备不可用",
    ErrorCode.GPU_EXCLUSIVE_BUSY: "显存协调中（推理被训练独占）",
    ErrorCode.TRAINING_PROCESS_ABNORMAL_EXIT: "训练进程异常退出",
    ErrorCode.PIPELINE_STAGE_FAILED: "流水线阶段执行失败",
    ErrorCode.PIPELINE_CONFIG_LOCKED: "配置已锁定（运行中不可编辑）",
    ErrorCode.PIPELINE_DEPENDENCY_NOT_READY: "流水线依赖未就绪",
    ErrorCode.WEIGHT_DOWNLOAD_FAILED: "权重下载失败",
    ErrorCode.WEIGHT_FINGERPRINT_MISMATCH: "权重指纹校验失败",
    ErrorCode.MODEL_LOAD_OOM: "模型加载显存不足",
    ErrorCode.ENGINE_UNAVAILABLE: "推理引擎不可用（依赖或权重缺失）",
    ErrorCode.INFERENCE_FAILED: "推理执行失败",
    ErrorCode.INTERNAL_ERROR: "服务器内部错误",
    ErrorCode.DATABASE_ERROR: "数据库错误",
    ErrorCode.STORAGE_NOT_WRITABLE: "存储不可写",
    ErrorCode.VALIDATION_ERROR: "请求参数校验失败",
    ErrorCode.HTTP_ERROR: "请求处理失败",
}


class AppError(Exception):
    """业务异常：携带错误码、消息与 HTTP 状态，由统一处理器转为响应包。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str | None = None,
        http_status: int | None = None,
    ) -> None:
        """初始化业务异常。

        Args:
            code: 业务错误码。
            message: 面向客户端的消息；缺省取错误码默认文案。
            http_status: HTTP 状态码；缺省取错误码映射（未映射时 400）。
        """
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "请求处理失败")
        self.http_status = http_status or _HTTP_STATUS.get(code, 400)
        super().__init__(self.message)


def ok_response(data: Any = None, message: str = "ok") -> dict[str, Any]:
    """构造统一成功响应包 ``{code, data, message}``。"""
    return {"code": int(ErrorCode.OK), "data": data, "message": message}


def error_response(code: ErrorCode, message: str) -> dict[str, Any]:
    """构造统一错误响应包 ``{code, data, message}``。"""
    return {"code": int(code), "data": None, "message": message}


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    """业务异常处理器：返回 ``{code, data, message}`` 与映射的 HTTP 状态。"""
    return JSONResponse(
        status_code=exc.http_status,
        content=error_response(exc.code, exc.message),
    )


async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    """未捕获异常处理器：统一按 9001 内部错误返回。"""
    return JSONResponse(
        status_code=500,
        content=error_response(ErrorCode.INTERNAL_ERROR, "服务器内部错误"),
    )


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """请求参数校验失败处理器：HTTP 400 + 信封 code=9004，字段明细入 data.errors。"""
    errors = [
        {
            "loc": [str(part) for part in err.get("loc", ())],
            "msg": str(err.get("msg", "")),
            "type": str(err.get("type", "")),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=400,
        content={
            "code": int(ErrorCode.VALIDATION_ERROR),
            "data": {"errors": errors},
            "message": _DEFAULT_MESSAGES[ErrorCode.VALIDATION_ERROR],
        },
    )


async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """框架 HTTP 异常处理器：保持原 HTTP 状态，包入统一信封（code=9005）。"""
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(ErrorCode.HTTP_ERROR, str(exc.detail)),
    )
