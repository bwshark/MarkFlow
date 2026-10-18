# MarkFlow · YOLO 智能标注与训练工具

MarkFlow 是一条「VLM 预标注 → SAM2.1 掩膜精修 → 人工审核 → 快照入训」的智能标注与训练工作台；
另提供一键流水线（AutoPipeline）一次配置跑出基线（随 M3 交付）。

> **当前进度**：T01（项目基础设施与双端骨架）、T02（后端数据层 + 认证授权 + 项目/数据集 CRUD）已完工；
> T03/T04（分片上传与导入导出 / 智能标注闭环）按 `docs/design/M1-M2-architecture.md` 任务列表依次施工。

## 目录导览

```
MarkFlow/
├── backend/                  # FastAPI 后端（Python 3.13 + SQLAlchemy 2.0 + Alembic）
│   ├── app/                   # 应用代码（api/services/models/schemas/pipeline/inference/workers/streaming/storage/core）
│   ├── migrations/            # Alembic 迁移（versions/ 一次 baseline，T02 落地 0001）
│   └── scripts/               # 初始化脚本（init_db.py 等，T02 起）
├── frontend/                 # Vue3 + Vite + TS + Ant Design v4 主题定制
│   └── src/
│       ├── styles/            # tokens.css（原型逐字拷贝）+ antd-theme.ts（§1.3.1 映射）+ global/components.css
│       ├── i18n/ locales/     # vue-i18n 中英双语（key 命名 `页面.模块.元素`）
│       ├── stores/            # Pinia（ui 主题/语言/侧栏；auth/project/... 随任务落地）
│       ├── components/        # 自绘组件（layout/canvas/uploader/sse/provenance/status/charts/common）
│       └── views/             # 页面视图
├── deploy/
│   ├── docker/compose.yml     # 拓扑 A：PostgreSQL 15+ 容器（卷持久化 + 健康检查）
│   └── scripts/               # init-storage.sh（storage 分层目录初始化）
├── docs/design/               # 架构设计（唯一施工依据）
└── prototype/                 # 23 屏高保真原型（视觉基准，assets/tokens.css 为设计令牌唯一事实源）
```

## 快速开始（开发环境）

前置：Docker、**uv（后端 Python 运行环境唯一管理工具，自带/可安装任意 CPython 3.13）**、Node 22+。

### 1. 数据库（Docker，默认只起 DB，后端本机跑以直连 GPU）

```bash
docker compose -f deploy/docker/compose.yml up -d
docker exec markflow-postgres pg_isready -U markflow -d markflow
```

> 注：宿主机 5432 已被本机其他项目容器（dataagent-postgres-dev）占用，MarkFlow 的
> PostgreSQL 映射到 **5433**（compose.yml 与 backend/.env 同口径）；5432 空闲时可改回。

### 2. 后端（Python 运行环境 = uv）

```bash
cd backend
cp .env.example .env

# ① 创建/复用虚拟环境（uv venv；隔离铁律：venv 位于受管运行时目录下，禁止全局安装）
#    Windows 下解释器也可传受管绝对路径：--python C:/Users/xinmi/.workbuddy/binaries/python/versions/3.13.12/python.exe
uv venv "C:/Users/xinmi/.workbuddy/binaries/python/envs/markflow" --python 3.13

# ② 安装依赖（uv pip 与 pip 用法一致；镜像源读 backend/pyproject.toml 的 [tool.uv]，无需每次传 -i）
#    T01 子集依赖（完整清单见 requirements.txt，分批安装策略见下文「依赖分批安装」）
uv pip install --python "C:/Users/xinmi/.workbuddy/binaries/python/envs/markflow/Scripts/python.exe" \
    "fastapi>=0.115,<1.0" "uvicorn[standard]>=0.30,<1.0" "pydantic-settings>=2.3,<3.0" \
    "SQLAlchemy>=2.0.30,<3.0" "alembic>=1.13,<2.0" "psycopg[binary]>=3.2,<4.0"

# ③ 激活后按常规方式运行（venv 为标准布局，激活与 python -m venv 创建的完全一致）
source "C:/Users/xinmi/.workbuddy/binaries/python/envs/markflow/Scripts/activate"   # Windows: ...\Scripts\activate

# ④ 测试库（一次性）：与开发库物理隔离，pytest 只跑它，绝不污染 markflow 开发库
docker exec markflow-postgres createdb -U markflow markflow_test

# ⑤ 开发库初始化（T02 起）：建库（如缺）→ alembic upgrade head → 种子 5 角色 + 默认 admin
python -m scripts.init_db
#   口令走环境变量覆盖：ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_DISPLAY_NAME（默认 admin / admin123）
#   幂等：角色与管理员已存在则跳过；只造角色+管理员，不造业务假数据（设计 §3.3）

alembic -c migrations/alembic.ini current          # 应显示 0001 (head)（T02 起已建 baseline）
uvicorn app.main:app --port 8000
curl http://127.0.0.1:8000/health                 # {"code":0,"data":{"status":"up",...},"message":"ok"}
```

### 2.1 测试

```bash
cd backend
python -m pytest                                   # 38 用例：认证/项目/数据集/类别/契约/角色矩阵
python -m ruff check .                             # lint（行宽 120；迁移文件 E501 豁免）
```

> **uv 运行环境约定**（详见设计文档 §6.1）：
> - 虚拟环境**只由 `uv venv` 创建/接管**，安装**只走 `uv pip install`**（禁 `pip install` / `python -m pip`，避免双轨漂移）；
> - Python 版本由 uv 解析（`--python 3.13`），本机实测 CPython 3.13.14；
> - 镜像源集中在 `backend/pyproject.toml` 的 `[tool.uv] index-url`（阿里源），临时覆盖用环境变量 `UV_INDEX_URL`；
> - 升级/重装：`uv pip install --python <venv>/Scripts/python.exe -r requirements.txt`（或按任务分批，见下文）。

### 3. 前端

```bash
cd frontend
npm install          # .npmrc 已配 npmmirror 源
npm run dev          # http://localhost:5173
npm run build        # vue-tsc --noEmit + vite build
```

登录页 → 点击「进入工作区」进入 AppShell 壳层；顶栏可切换主题（暗/亮）与语言（中/EN），
均持久化 localStorage 并与 AntD locale 联动。导航项点击后显示「即将上线」空态（T03/T04 接线真实路由）。

### 4. 存储目录初始化

```bash
bash deploy/scripts/init-storage.sh        # 生成 backend/storage/{projects,datasets,uploads,weights,training}
```

## 国内镜像源

| 层 | 配置 | 落点 |
|---|---|---|
| Python 包（uv） | `index-url=https://mirrors.aliyun.com/pypi/simple/` | `backend/pyproject.toml` 的 `[tool.uv]`（临时覆盖：环境变量 `UV_INDEX_URL`） |
| torch | cu124 wheel 源（官方 / 交大镜像二选一） | T04 安装命令 |
| npm | `registry=https://registry.npmmirror.com` | `frontend/.npmrc` |
| 模型权重 | `WEIGHT_SOURCE=auto` / `HF_ENDPOINT=https://hf-mirror.com` / `MODELSCOPE_CACHE` | `backend/.env.example` |

## 依赖分批安装（requirements.txt 全量声明 vs 按任务安装）

`requirements.txt` 按设计文档 §6.1 **全量声明** M1+M2 运行依赖；实际安装按任务分批，避免解析器反复重算 torch。安装命令统一走 uv：

```bash
UV_PY="C:/Users/xinmi/.workbuddy/binaries/python/envs/markflow/Scripts/python.exe"   # venv 解释器路径

# T01（已装）：fastapi / uvicorn[standard] / pydantic-settings / SQLAlchemy / alembic / psycopg[binary]
uv pip install --python "$UV_PY" "fastapi>=0.115,<1.0" "uvicorn[standard]>=0.30,<1.0" \
    "pydantic-settings>=2.3,<3.0" "SQLAlchemy>=2.0.30,<3.0" "alembic>=1.13,<2.0" "psycopg[binary]>=3.2,<4.0"

# T02（已装）：pyjwt / bcrypt / httpx（TestClient）+ 开发依赖 pytest / pytest-asyncio / ruff
# T03（随上传导入导出）：python-multipart / aiofiles / pillow / numpy / opencv-python-headless / pycocotools / lxml
# T04（随推理链路）：torch（cu124 wheel 源）→ transformers / accelerate / sam2 / autodistill
# M3（训练队列）：ultralytics（与 torch 版本联动）
```

- torch 国内 wheel 源（二选一）：`--index-url https://download.pytorch.org/whl/cu124`（官方，慢）或上海交大镜像 `https://mirror.sjtu.edu.cn/pytorch-wheels/cu124`；
- sam2 官方包来自 GitHub：`uv pip install git+https://github.com/facebookresearch/sam2`（权重走 ModelScope，代码走 GitHub，见设计文档 §1.6）。

## 规范速查

- 后端：Google 风格 docstring、全量类型注解、SQLAlchemy 2.0 `Mapped` 风格、统一响应 `{code, data, message}`（错误码见 `backend/app/core/errors.py`）
- 前端：TS strict、组件 `<script setup lang="ts">`、文案 100% i18n key、技术指标名（mAP50-95/Kappa/ECE/TIDE/McNemar/ontology/provenance/fingerprint/NMS/IoU/SSE 等）永不翻译
