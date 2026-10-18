"""自动标注与掩码精修端点（规格 §11.4 / F-P0-03 / F-P0-04）。

- ``POST /datasets/{id}/annotate/auto``：VLM 批量自动标注（Rex-Omni 主链路）；
- ``POST /datasets/{id}/annotate/sam-mask``：SAM2.1 框 → Mask 精修。

自动标注为同步批处理（受 ``AUTO_ANNOTATE_MAX_IMAGES`` 限制）；SSE 增量进度随 M3 训练通道统一接入。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, DbSession, require_dataset_member
from app.core.errors import ok_response
from app.models.dataset import Dataset
from app.schemas.autolabel import AutoAnnotateIn, AutoAnnotateOut, SamMaskIn, SamMaskOut
from app.schemas.common import ApiResponse
from app.services.autolabel_service import AutoLabelService, SamRefineService

router = APIRouter(tags=["autolabel"])


@router.post(
    "/datasets/{dataset_id}/annotate/auto",
    response_model=ApiResponse[AutoAnnotateOut],
    summary="触发 VLM 自动标注（Rex-Omni 主链路）",
)
def auto_annotate(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    dto: AutoAnnotateIn,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """批量检测并写入标注，携带 confidence 与 provenance（source=vlm_*）。"""
    return ok_response(AutoLabelService.auto_annotate(dataset, dto, user, db))


@router.post(
    "/datasets/{dataset_id}/annotate/sam-mask",
    response_model=ApiResponse[SamMaskOut],
    summary="SAM2.1 掩码精修（框 → Mask）",
)
def sam_mask(
    dataset: Annotated[Dataset, Depends(require_dataset_member())],
    dto: SamMaskIn,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, object]:
    """对指定框精修轮廓，标注原地升级为 polygon（source=sam21 + 血缘流水）。"""
    return ok_response(SamRefineService.refine(dataset, dto, user, db))
