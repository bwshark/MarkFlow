"""``/api/v1`` 聚合路由（挂载点）。

各模块路由在此 include 注册：auth / projects / datasets / categories（T02）；
upload / transfers（导入导出划分）/ snapshots（T03）；annotations / autolabel（M2）；
training/pipeline（M3）。
"""

from fastapi import APIRouter

from app.api.v1 import (
    annotations,
    auth,
    autolabel,
    categories,
    datasets,
    images,
    projects,
    snapshots,
    transfers,
    upload,
)

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(datasets.router)
api_router.include_router(categories.router)
api_router.include_router(upload.router)
api_router.include_router(images.router)
api_router.include_router(transfers.router)
api_router.include_router(snapshots.router)
api_router.include_router(annotations.router)
api_router.include_router(autolabel.router)
