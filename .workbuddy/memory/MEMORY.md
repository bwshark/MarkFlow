# MarkFlow 项目长期记忆

## 项目定位
- **MarkFlow** = YOLO 智能标注与训练工具（中文副标"智能标注与训练"），基于 autodistill 二次开发 + 自研 WebUI
- 核心承诺：质量可度量（IAA/噪声/mAP+CI）、数据飞轮闭环、可证伪可复现（金标准回归 + 快照指纹 + 种子）
- 领域场景：畜牧（牛只检测，6 类：cattle/feeder/person/vehicle/calf/trough）

## 关键文档位置
- 需求规格 v2.1（研发依据）：`docs/YOLO智能标注与训练工具需求规格说明书.md`（P0×16 / P1×14 / P2×8；PostgreSQL DDL 到列级；§11 API；§14 M1-M6，v1.0 = M1-M4）
- 原型（23 屏）：`prototype/`，设计系统 MarkFlow Graphite（`assets/tokens.css` + `app.css` + `shell.js`），过程文档 `_design/01~03`
- v2.1 关键调整：Alembic v1.0 落地（F-P0-15）；AutoPipeline「一键流水线」由 P1 提升至 P0/F-P0-16，M1 后段落地

## 技术栈（规格 §2.1）
- 前端 Vue3 + Vite + TypeScript（规格写 Ant Design，原型为零依赖自绘设计系统——**落地路线待用户拍板**）
- 后端 Python + FastAPI + PostgreSQL 15+ + Alembic；autodistill 仅作标注管线引擎，Base Model 适配层自研（Rex-Omni xyxy 透传）
- 推理：Rex-Omni-3B（主）/ LocateAnything-3B（备）/ SAM2.1（Mask 精修）/ SAM3（P1 文本通道）；训练 Ultralytics YOLO v8/v11/v26
- monorepo 结构规格 §2.6 已定义（backend/ frontend/ deploy/），**尚未初始化**

## 本机环境（2026-10-18 实测）
- GPU：RTX 4060 Laptop **8GB**（驱动 560.94）——低于规格建议 12GB；同机需串行协调（训练前卸载推理模型），建议小模型 + 小 batch
- Docker 29.8.1 可用（PostgreSQL 用容器）；psql 未安装
- **后端 Python 运行环境 = uv**（用户指定，2026-10-18）：uv 0.7.12 位于 `C:\Users\xinmi\.local\bin\uv.exe`；venv 只由 `uv venv` 创建/接管、安装只走 `uv pip install --python <venv>/Scripts/python.exe`（禁 pip/python -m pip 混用）；镜像源在 `backend/pyproject.toml` 的 `[tool.uv] index-url`（阿里源）
- venv（主，方案 B 落地 2026-10-18）：`D:/Workspace/study/MarkFlow/backend/.venv`（uv 创建、`--seed` 注入 pip，Python 3.13.14；T01+T02+dev 全装齐，50 包含 seed）。`backend/.gitignore` 已忽略 `.venv/`
- venv（旧，集中式）：`C:/Users/xinmi/.workbuddy/binaries/python/envs/markflow`（仅早期纯 Python 子集，缺 numpy/opencv/pycocotools/lxml，建议弃用）
- **依赖约束修正**：`numpy` 在 pyproject.toml/requirements.txt 原为 `>=1.26,<2.0`，但 **Python 3.13 无 numpy 1.26 的 wheel（cp313 从 numpy 2.0 起才有）**，已放宽到 `numpy>=2.0`（实际装 2.5.4）。opencv→5.0、lxml→6.1、pycocotools→2.0.11（cp313 wheel 可用）
- Python：managed `C:/Users/xinmi/.workbuddy/binaries/python/versions/3.13.12/python.exe`（3.13.14）
- PG 容器 `markflow-postgres`（postgres:16，宿主 **5433**→容器 5432，5432 被 dataagent 项目占用；16-alpine 镜像源损坏勿用）；测试库 `markflow_test`
- 本机 8017 等低位端口被 Windows 保留（WinError 10013），起服务用高位端口（如 18117/18118）
- **跨项目端口撞号（2026-10-18 踩坑，已修）**：DataAgent 项目（`D:/Workspace/study/ai-tools/DataAgent`）前端 vite 占 `[::1]:5173`、后端 uvicorn 占 **8000**（MCP 8001）。MarkFlow 前端 vite 占 `127.0.0.1:5173`（IPv4），原 `vite.config.ts` 默认代理 `8000` → DataAgent 后端，登录请求被串台收到 `401 Authentication invalid【Miss Token[X-DATAAGENT-TOKEN]!】`。已把 `vite.config.ts` 默认代理改为 `http://127.0.0.1:18117`，`app/main.py` docstring 同步。**结论：MarkFlow 后端固定 18117，永远不要代理到 8000**；启动 vite 时若 shell 有 `VITE_BACKEND` 环境变量需一并核对

## 后端已落地能力（截至 2026-10-18）
- **T02**：auth / projects / categories / datasets CRUD + Alembic `0001_baseline`（14 表）
- **T03**：分片上传（`services/upload_service.py`）、导入导出划分（`api/v1/transfers.py` + `services/export_service|import_service`）、快照（`api/v1/snapshots.py` + `services/snapshot_service.py`）
- **M2 后端**：`app/engine/`（stub 确定性引擎 / rex_omni+locate_anything 适配 / sam21 精修 / 模型池 / NMS）、标注读写留痕与审核（`api/v1/annotations.py`）、自动标注与掩码精修（`api/v1/autolabel.py`）
- **图片素材端点**（画布刚需）：`GET /datasets/{id}/files`（分页/状态/搜索/标注数）、`GET /images/{id}`、`GET /images/{id}/file`（FileResponse + ETag）；`services/image_service.py` 的 `resolve_file` 强制路径限定在 storage_root 内
- 测试 **87** 用例全绿；`ruff check app tests` 全通过
- 关键实现约定：
  - `image.split` 划分确定性（seed 缺省 = dataset.id），`/datasets/{id}/split` 落库
  - 快照 manifest 落 `storage/projects/{pid}/datasets/{did}/.markflow/snapshots/v{n}/manifest.json`
  - 导出 ZIP 临时文件落 `.exports/`，响应后 BackgroundTask 删除；快照 ID/指纹经响应头回传
  - `annotation.source` 受 DB check 约束：manual / vlm_rex / vlm_locate / sam21 / sam3 / track / import
  - 标注保存为**全量替换**语义（画布提交全量），diff 写 `annotation_history`
  - **diff 回溯**：`submit` / `review_*` 也写 history（diff 为空）且与 `modify` 同版本号但 id 更大，故 `AnnotationService.diff()` 必须跳过无实质内容的记录（`_has_content`），否则审核台提交后永远看到空差异
  - **审核备注落库**：`review` 的 reason 在驳回时写 `reject_reason`，通过时写 `diff_json.comment`（不丢信息）
  - `INFERENCE_ENGINE` 默认 `stub`（无 GPU 开发用）；真实引擎缺依赖/权重一律 503，不静默降级

## 前端已落地（截至 2026-10-18）
- 技术选型：**Ant Design Vue 4 + 设计 token（tokens.css / antd-theme.ts）**，暗色为基准、支持亮色
- M1 页面：登录（真实 JWT）、项目列表、数据集列表、上传（直传/分片）
- M2 页面：**标注工作台 `views/AnnotateView.vue`**（三栏 + 画布 + 图层 + 留痕 + 自动标注/SAM/NMS/提交审核）
- M2 页面：**审核台 `views/ReviewView.vue`**（待审队列 + 差异叠加画布 + 差异账本 + 版本时间轴 + 通过/驳回），路由 `/app/projects/:projectId/review`
  - 画布只读（库内 `readonly = true`，保留选中/缩放/平移），需改标注走「去标注台修正」
  - 三视图：差异叠加（新增绿实线 / 删除红长虚线 / 修改黄点线 / 未变中性细虚线）/ 提交版 / 上一版；后两者回到来源色相 + 置信度线型
  - 增量 diff → 前后两版集合的还原逻辑在 `utils/annotation-diff.ts`（纯函数 + vitest 8 例）
  - 侧栏「审核台」徽标接真实待审数（`context.pendingReview`，壳层拉取 + 审核台回写）
- M2 页面：**自动标注 `views/AutoAnnotateView.vue`**（引擎/ontology caption/阈值/作用范围/预跑 dry_run/本次会话运行），路由 `/app/projects/:projectId/datasets/:datasetId/auto`
  - **dry_run 预跑**（后端 `AutoAnnotateIn.dry_run`）：只检测统计不写库，返回 `preview[]`（每图框数 + 平均置信度），用于校准耗时/框数；正式运行同参数才落库
  - 预跑遵守与正式运行相同的作用范围：默认「仅未标注」会跳过已有标注的图，预跑结果为空属正常（需切「全部样本」= overwrite 才覆盖已标注图）
- **画布引擎 = 自研 `D:\Workspace\Codes\sciherd-image-tag`**（用户指定，勿换第三方），已增强 `hatch`（45° 斜纹）并重新打包为 `frontend/vendor/sciherd-image-tag-1.0.0.tgz`
- API 基址：`VITE_API_BASE` 默认 **`/api/v1`**（后端聚合前缀；写成 `/api` 会 404）
- 坐标换算与置信度视觉映射集中在 `utils/annotate-geometry.ts`（纯函数 + vitest 13 例）；后端归一化 box=`[xc,yc,w,h]`，画布用原图像素 `[[x0,y0],[x1,y1]]`
- 验证命令：`vue-tsc --noEmit` / `vite build` / `vitest run src/utils/__tests__`
- 实测端口：后端 18117、前端 15173/5173 可绑定（8000 在本机沙箱曾被拦）；dev 登录账号 `demo / demo-pass-123`（项目 7 =「M2 画布验收」，数据集 7 =「画布演示集」，图 103–106 可作审核台演示数据）
- **踩坑**：
  - `storage_root()` 必须返回绝对路径（否则 `image.file_path` 落相对路径后读取二次拼接 → 404）
  - AntD `<Switch>` / `<Input.TextArea>` 等组件在 `<script setup>` 必须显式 import（tsc 不报模板解析错误）
  - 分页参数 `page_size` **上限 100**（`PageParams` 校验），传 200 会 400 且前端表现成「列表为空」
  - 本机内存紧张：pytest 会在 import numpy 时 `MemoryError`（0 输出、exit=1），关掉 Chromium / dev server 后重跑即正常；`vite build` 偶发 `Fatal process out of memory` 与 `realpath UNKNOWN`，加 `NODE_OPTIONS=--max-old-space-size=4096` 并重试即可
- 浏览器验收：agent-browser 需 `run_in_background` 执行（前台易被 SIGTERM）；**每条 Bash 调用各自起独立 Chromium（localStorage 清空），整条流程（登录→跳转→操作）必须写在同一条 Bash 命令里**，否则中途被拉回 `/login`；`close --all` 后同理需重新登录；视口用 `agent-browser set viewport 1440 900`（`open --viewport` 常不生效）；同一页面重复 `eval` 用 `const` 会重复声明，改用 IIFE
- agent-browser 选择器踩坑：`>> nth=0` 与 `text=` 在该版本不可靠；antdv Button 被 Tooltip 包裹时 `click` 可能被浮层拦截。**稳妥做法：`eval` 里 `document.querySelectorAll(...)[i].click()` 直接派发 DOM 事件**（能触发 Vue `@click`）；注意同名 class 有多处（如 `.aa-chip` 前 3 个是引擎芯片，非作用域芯片），要用 `textContent.includes()` 区分
- 本机 `http_proxy` 指向 127.0.0.1:1928，curl/httpx/Chromium 访问本地服务需绕过（curl `--noproxy '*'`、httpx `trust_env=False`、调用 agent-browser 的 Bash 里 `unset http_proxy https_proxy`）

## 设计系统铁律（原型沉淀，前端实现必须遵守）
1. 来源用色相：6 色 Provenance 固定映射（manual 白 / vlm_rex 橙 / sam21 青柠 / al_recommend 粉 / import 板岩 / track 青绿），8px 圆点 + 2px 描边
2. 置信度用线型：≥0.7 实线 / 0.4–0.7 虚线 / <0.4 虚线 + 45° 斜纹；两者永不占同一填充面积
3. 状态语义唯一且色+形状双编码：任务（queued/running/succeeded/failed/cancelled/recovering）、金标准（draft/arbitrated/frozen）、门禁（pass/fail）、噪声（suspect/filtered/downweighted）
4. 可追溯性：标签/数据集处 source + fingerprint 必在一跳内可见（列表 12 位十六进制，详情完整值）
5. 基准 1440 桌面，暗色为设计基准；图表全部手写内联 SVG；示例数据跨页自洽（24,116 框 / 8,420 样本 / 快照 a3f9c2e14d7b）

## 协作约定
- 用户明确禁止模型执行任何 git 写操作（提交/推送由用户本人掌控）
- SOP：software-company 专家团（齐活林主理 → 许清楚 PRD → 高见远架构 → 寇豆码工程 → 严过关 QA）
