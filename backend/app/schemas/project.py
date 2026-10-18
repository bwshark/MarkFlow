"""项目与成员 DTO（规格 §11.2 / 设计 §3.4）。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel

# 任务类型（创建时锁定，F-P0-01）
TaskType = Literal["detection", "segmentation"]
# 项目内角色（与全局角色同集合）
ProjectRole = Literal["ANNOTATOR", "REVIEWER", "TRAINER", "QUALITY_ENGINEER", "ADMIN"]


class ProjectCreate(ApiModel):
    """创建项目（锁定 task_type）。"""

    name: str = Field(min_length=1, max_length=128, description="项目名")
    description: str | None = Field(default=None, max_length=512, description="项目描述")
    task_type: TaskType = Field(description="任务类型（创建后锁定）")


class ProjectUpdate(ApiModel):
    """编辑项目。

    ``task_type`` 字段仅用于**显式拒绝**：创建后任何接口不可改（F-P0-01），
    携带即返回 2002（TASK_TYPE_LOCKED）。
    """

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=512)
    task_type: str | None = Field(default=None, description="携带即被拒绝（2002）")


class ProjectOut(BaseModel):
    """项目输出。"""

    id: int
    name: str
    description: str | None
    task_type: str
    status: int
    storage_path: str
    owner_user_id: int
    my_role: str | None = Field(default=None, description="当前用户在该项目的角色")
    created_at: datetime
    updated_at: datetime


class MemberAdd(ApiModel):
    """添加成员并设项目内角色。"""

    user_id: int = Field(description="用户 ID")
    role_code: ProjectRole = Field(description="项目内角色")


class MemberOut(BaseModel):
    """项目成员输出。"""

    user_id: int
    display_name: str
    role_code: str
