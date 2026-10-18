"""类别字典 DTO（规格 §11.4 类别端点 / 设计 §3.4）。"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel


class CategoryCreate(ApiModel):
    """新增类别。"""

    project_id: int = Field(description="所属项目 ID")
    name: str = Field(min_length=1, max_length=64, description="类别名（同项目唯一）")
    supercategory: str | None = Field(default=None, max_length=64, description="父类别")
    color: str | None = Field(default=None, max_length=16, description="画布显示色")


class CategoryUpdate(ApiModel):
    """重命名/合并/禁用类别（触发 schema 迁移记录，规格 §6.3）。"""

    name: str | None = Field(default=None, min_length=1, max_length=64, description="新类别名")
    supercategory: str | None = Field(default=None, max_length=64)
    color: str | None = Field(default=None, max_length=16)
    enabled: bool | None = Field(default=None, description="启用/禁用")


class CategoryOut(BaseModel):
    """类别输出。"""

    id: int
    project_id: int
    name: str
    supercategory: str | None
    color: str | None
    enabled: bool
    created_at: datetime
