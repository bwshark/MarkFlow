# MarkFlow M1+M2 增量架构设计与任务分解

> 版本：v1.2（M1+M2 连排增量设计；v1.1 修订：应用用户裁决 2026-10-18，AutoPipeline 与训练队列后移 M3、中英双语同步交付）
> 修订记录：
> - v1.0（2026-10-18）：首版，M1+M2 连排覆盖（含 AutoPipeline 后段）
> - v1.1（2026-10-18）：① AutoPipeline 与训练队列整体后移 M3（T05 移出本次范围、baseline 收缩为 14 表、SSE 切分、金标准回归执行随 M3）；② 中英双语（vue-i18n）随首版同步交付（T01/T03/T04 连锁）
> - v1.2（2026-10-18）：**后端 Python 运行环境统一为 uv**（用户指定）：虚拟环境只由 `uv venv` 创建/接管、安装只走 `uv pip install`；镜像源集中于 `backend/pyproject.toml` 的 `[tool.uv] index-url`（阿里源）；原 T01 用 `python -m venv` 建的 venv 已由 uv 接管并复验（imports + alembic 连库通过），依赖按 T01/T02 两批装齐（见 §6.1「后端 Python 运行环境（uv）」）
> 作者：架构师 高见远（Gao）
> 日期：2026-10-18
> 输入基线：
> - 研发基准：《YOLO 智能标注与训练工具需求规格说明书》**v2.1**（下文简称"规格 §X"）
> - 视觉与交互基准：`prototype/`（23 屏高保真原型，MarkFlow Graphite 设计系统，`assets/tokens.css` + `assets/app.css` + `_design/02-design-system.md`）
> - 主理人拍板 4 项决策：① 前端 Ant Design 主题定制；② GPU 同机紧缩模式（RTX 4060 Laptop 8GB）；③ 模型权重国内镜像；④ M1+M2 连排一次覆盖
> - 环境事实：monorepo 未初始化；Windows 开发机（Git Bash）；Docker 29.8.1（PostgreSQL 15+ 容器化）；Python managed 3.13；Node 22/24；**严禁模型执行任何 git 写操作**
> 读者：工程师（寇豆码）—— 本文档是唯一施工依据，任务列表即施工顺序

---

## 0. 总览（一页结论）

| 项 | 结论 |
|---|---|
| 交付范围 | M1 基础框架 + M2 智能标注闭环，连排一次交付；**AutoPipeline（F-P0-16）与训练队列（F-P0-09）不在本次范围，整体后移 M3**（用户裁决 2026-10-18，见文末"规格偏离记录"） |
| 后端 | Python 3.13 + FastAPI 分层（api/services/models/schemas/pipeline/inference/workers/streaming/storage）；PostgreSQL 15+（Docker 容器）+ SQLAlchemy 2.0 + Alembic 一次 baseline（14 张 M1+M2 表）；训练串行队列与 AutoPipeline 编排为 M3 设计，本文保留参考（§4.3/§4.5 标注 M3） |
| 前端 | Vue3 + Vite + TypeScript + **Ant Design v4 主题定制**：MarkFlow tokens.css 全量拷贝为 CSS 变量层（暗色基准 + 亮色映射），AntD 静态 token 逐项映射（见 §1.3.1 映射表）；差异化组件全部自绘（Canvas 画布/训练轨道/图例/门禁/血缘/SSE）；图表**自绘 SVG，不引入 @antv**；**中英双语（vue-i18n）随首版同步交付** |
| autodistill | 仅作引擎集成：`autodistill_wrapper`（CaptionOntology + BaseModel 接口 + predict；Target Model 训练触发为 M3）+ 自研 `rex_omni_adapter`（xyxy 绝对坐标透传）+ `sam_adapter`（SAM2.1 仅 Mask 精修）；包依赖冲突风险以"最小接口自实现兜底"策略控制（见 §1.4） |
| GPU | 同机紧缩模式（设计保留）：模型池全局单实例（可配置退化）+ 引用计数 + 闲置卸载 + `acquire_exclusive("training")` 训练前显存回收 + `device=cpu` 兜底；**M1+M2 仅落地模型池能力，训练触发在 M3** |
| 权重 | ModelScope / hf-mirror 双源切换（`WEIGHT_SOURCE`）；本地缓存 + SHA-256 指纹校验；`deploy/scripts/fetch-weights.sh` 预下载（YOLO 预训练权重属 M3） |
| 建表 | **一次 baseline revision（0001）覆盖 M1+M2 所需 14 张表**；training_task / training_queue / model_version / pipeline 四表移 M3 revision 0002；autogenerate 工作流标准化 |
| 任务 | 本次 **4 个任务（T01~T04）**，线性依赖链，粒度到"一批相关文件"；T05（训练队列 + AutoPipeline）为 **M3 任务**，§7 文末单独成节保留供 M3 参考 |
| **规格偏离记录** | **用户裁决 2026-10-18**（主理人齐活林转达）：AutoPipeline（F-P0-16）与训练队列（F-P0-09）整体后移 M3；规格 §14.1 的 M1 验收口径"AutoPipeline 一键完成标注→数据集→训练入队"相应调整为 **M3 验收**；F-P0-13 金标准三件套按 v1.0（=M1-M4）口径交付，其中回归验证执行随 M3 模型来源就绪后落地，不违反规格 |

---

## Part A · 系统设计

## 1. 实现方案与框架选型

### 1.1 核心技术难点与对策

| # | 难点 | 对策 | 依据 |
|---|---|---|---|
| D1 | 10GB 分片上传 + 断点续传，且要能跨后端重启恢复 | 上传会话**落盘**（`storage/uploads/{upload_id}/meta.json` + `parts/`），不依赖内存；init 时同文件名+size 命中即返回已传分片清单；complete 时整体 MD5/SHA-256 + 大小 + 白名单/MIME 三重校验后原子 rename 入库 | 规格 F-P0-08、§13.1 |
| D2 | 单机 8GB 显存下"推理模型常驻"与"训练独占"争抢 | 模型池统一管生命周期：全局单实例（单用户默认）+ 引用计数 + 闲置卸载 + **训练前显存回收协调**（`acquire_exclusive` 上下文管理器：卸载全部推理模型、阻止新加载、`empty_cache()`）；SSE `/sse/models` 广播池状态 | 规格 §12.4、§2.4 拓扑 A；主理人决策 ② |
| D3 | autodistill 依赖 torch/transformers 版本与 Ultralytics 潜在冲突 | autodistill 只取其 `CaptionOntology` + `BaseModel` 抽象接口；适配层全部自研；若环境解析失败，**兜底方案：在 `pipeline/` 内以最小自实现替代其接口**（不引包，仅复刻两个轻抽象），保证主链路不被第三方依赖阻塞 | 规格 §2.3、§12.6 |
| D4 | SSE 断线丢进度 | "连接即全量快照 + 增量推送 + seq 序号 + 心跳"；客户端丢 seq 或断线→重连先拉快照再订阅；`recovering` 独立视觉态 | 规格 §12.3、🔧修正 #6 |
| D5 | 训练崩溃/服务重启后队列状态失真 | 队列状态实时写 PostgreSQL；启动时扫描 `running` 任务置 `recovering`，按策略重试或标记 failed；子进程 PID 记录用于取消与清理 | 规格 §12.5 |
| D6 | 暗色基准设计系统与 AntD 默认亮色营销风的冲突 | AntD 全量 token 覆盖（§1.3.1 逐项映射）+ `darkAlgorithm`；自绘组件走 MarkFlow CSS 变量层；**主按钮反色策略**（白底黑字，禁 accent 底白字） | 原型 `02-design-system.md` 关键决策 1；主理人决策 ① |
| D7 | 置信度/血缘元数据强制落库（F-P0-14） | 自动标注/导入/人工修正/审核五类写入口统一过 `provenance_service` 采集；标注内容 JSON 落盘、DB 仅存索引与冗余常用结构 | 规格 §6.1、§12.2 |
| D8 | 权重获取受网络制约 | ModelScope/hf-mirror 切换 + 本地缓存 + SHA-256 校验 + `.env.example` 全部暴露开关 | 主理人决策 ③ |

### 1.2 后端分层架构（FastAPI）

```
浏览器 ──REST/SSE──> FastAPI（单进程，uvicorn）
                      ├─ api/v1/        路由层：参数校验、鉴权依赖、响应包装（禁止写业务）
                      ├─ schemas/       Pydantic DTO（请求/响应，与 frontend/src/api/types.ts 对齐）
                      ├─ services/      业务逻辑层（事务边界在此）
                      ├─ models/        SQLAlchemy 2.0 ORM（DeclarativeBase + Mapped 类型注解）
                      ├─ pipeline/      autodistill 集成与模型适配层（rex_omni/sam/ontology）
                      ├─ inference/     模型池 + 统一推理入口 + 权重定位
                      ├─ workers/       后台执行：训练串行调度器、训练子进程、流水线执行器、通用任务执行器
                      ├─ streaming/     SSE 连接管理、事件协议、快照重建
                      ├─ storage/       文件系统分层目录、分片存储、标注 JSON 落盘
                      └─ core/          配置（pydantic-settings）、JWT/RBAC、依赖、错误码、日志
                           │
              ┌────────────┼───────────────┬────────────────┐
              ▼            ▼               ▼                ▼
        PostgreSQL(容器)  文件系统(storage/)  GPU(模型池/训练子进程)  ModelScope/HF(权重)
```

- **事务原则**：一个 service 方法 = 一个事务单元；跨模块编排（pipeline_service）只做调度与状态指针，不重复实现标注/训练逻辑（规格 §12.9 资源复用）。
- **进程模型约束（重要）**：训练队列是**单消费者串行调度器**，随 FastAPI lifespan 启动；因此 **生产/开发部署均限定单 uvicorn 进程**（多 worker 会破坏串行语义；将来拓扑 B 再拆独立 worker 进程）。训练本体以**独立子进程**运行（Ultralytics CLI/API），记录 PID，可杀可恢复。
- **存储分层**：PostgreSQL 只存元数据与索引；素材/标注 JSON/权重/日志/快照 manifest 全落盘（规格 §12.2）。

### 1.3 前端方案：Vue3 + Vite + TS + Ant Design 主题定制

#### 1.3.1 Ant Design Design Token ↔ MarkFlow tokens.css 逐项映射表

实现方式：`frontend/src/styles/antd-theme.ts` 导出 `darkTheme` / `lightTheme` 两个静态 `ThemeConfig`（token + components 两级），由 Pinia `ui store` 经 `<a-config-provider :theme>` 注入；**不使用** AntD v5 `cssVar` 模式（避免与自绘 CSS 变量层双轨漂移）。下表数值以原型 `assets/tokens.css` 为唯一事实源（暗色为基准，亮色为 `[data-theme="light"]` 映射）。

**颜色（color tokens）**

| MarkFlow token（暗色值） | AntD v5 token | 用途说明 |
|---|---|---|
| `--accent #4C8DFF` | `colorPrimary` | 聚焦环、2px 指示条、链接、图表色 1；**不用于主按钮底色** |
| `--accent-hover #6EA6FF` | `colorPrimaryHover` | 主色 hover |
| `--accent-text #6EA6FF` | `colorPrimaryText` / `colorLink` | 主色文字/图标（提亮过 AA） |
| `--accent-subtle rgba(76,141,255,.12)` | `colorPrimaryBg` | 主色浅底（选中工具、chip） |
| `--accent-border rgba(76,141,255,.35)` | `colorPrimaryBorder` / `controlOutline` | 主色描边、聚焦外环 |
| `--success #3DD68C` | `colorSuccess` | succeeded / gate-pass |
| `--warning #F5A524` | `colorWarning` | recovering / noise_suspect |
| `--danger #F2555A` | `colorError` | failed / gate-fail |
| `--info #4C8DFF` | `colorInfo` | running |
| `--text-primary #E8EBEF` | `colorText` | 标题/正文/数值 |
| `--text-secondary #A7B0BD` | `colorTextSecondary` | 次要信息 |
| `--text-tertiary #78828F` | `colorTextTertiary` | 表头/元信息/轴标签 |
| `--text-muted #565E6B` | `colorTextQuaternary` / `colorTextDisabled` | disabled/占位 |
| `--text-inverse #0B0D10` | （组件级）Button primaryColor | 主按钮反字 |
| `--border-hairline #22262E` | `colorBorder` | 全站默认 1px 描边 |
| `--border-soft rgba(255,255,255,.06)` | `colorBorderSecondary` | 卡内分隔/表格行线 |
| `--bg-app #0B0D10` | `colorBgLayout` | 页面底/沟槽 |
| `--bg-surface #101317` | `colorBgContainer` | 卡片/面板/表格底 |
| `--bg-elevated #161A20` | `colorBgElevated` | 弹层/工具栏/通知 |
| `--bg-inset #090A0C` | `colorBgSpotlight` | 输入井/表头/日志/代码 |
| `--bg-hover #1B2028` | `colorFill` | hover 叠加 |
| `--bg-active #232935` | `colorFillSecondary` | selected/pressed |
| `--neutral #8C93A8` | `components.Tag.defaultColor` 等（neutral 态） | queued/draft |

**字体/字号/圆角/描边/间距/尺寸（algorithm tokens）**

| MarkFlow token（值） | AntD v5 token | 说明 |
|---|---|---|
| `--font-sans`（Inter + 中文回退栈） | `fontFamily` | 与 tokens.css 同栈 |
| `--font-mono` | （不映射 AntD；自绘 `.num` 类） | 等宽 tabular 数字 |
| `--fs-13` | `fontSize` = 13 | 界面基准字号（AntD 默认 14，必须压到 13） |
| `--fs-12` | `fontSizeSM` = 12 | 表格单元/元信息 |
| `--fs-14` | `fontSizeLG` = 14 | 强调正文/卡片标题 |
| `--fs-16` | `fontSizeXL` = 16 / `fontSizeHeading3` | 区块标题 |
| `--fs-20` | `fontSizeHeading1` = 20 | 页面标题 |
| `--fs-24/32/40` | `fontSizeHeading2` = 24（其余 hero 数字自绘） | 指标大数字走自绘 MetricCard |
| `--radius-md 6px` | `borderRadius` = 6 | 卡片/面板 |
| `--radius-sm 4px` | `borderRadiusSM` = 4 | 按钮/输入/导航项 |
| `--radius-lg 8px` | `borderRadiusLG` = 8 | modal/drawer |
| `--radius-xs 2px` | `borderRadiusXS` = 2 | chip/标签内部 |
| `--border-w 1px` | `lineWidth` = 1 | 默认描边宽 |
| `--border-focus` + `--accent-border` | `lineWidthFocus` = 2、`controlOutline` = rgba(76,141,255,.35) | 聚焦环 |
| `--sp-4 8px` | `paddingXS` = 8 | 紧凑内距 |
| `--sp-5 12px` | `paddingSM` = 12 | 默认内距 |
| `--sp-6 16px` | `padding` = 16 | 宽松内距 |
| `--sp-8 24px` | `paddingLG` = 24 | 页面/弹层内距 |
| `--ctrl-h 32px` | `controlHeight` = 32 | 按钮/输入标准高 |
| `--ctrl-h-sm 24px` | `controlHeightSM` = 24 | 紧凑控件 |
| `--ctrl-h-lg 36px` | `controlHeightLG` = 36 | 大控件 |
| `--row-h 36px` | `components.Table.cellPaddingBlock` = 7（13px 字号下 ≈36px 行高） | 表格标准行高 |
| `--dur-* 120/180/240ms` | `motionDurationFast/Mid/Slow` | 动效 |
| 零阴影政策 | AntD v5 默认阴影淡；Modal/Drawer/Popover/Tooltip/Dropdown 用组件 token 或 CSS 覆盖为 `--shadow-overlay` / `--shadow-popover`（原型唯二允许投影） | 见原型关键决策 2 |

**关键组件级映射（components token，节选）**

| 组件 | 映射要点 |
|---|---|
| Button | **主按钮反色**：`primaryBg` = `--text-primary`（暗 #E8EBEF / 亮 #101317），`primaryColor` = `--text-inverse`，`primaryHoverBg` 提亮一档；`defaultBg` = `--bg-elevated`、`defaultBorderColor` = `--border-strong`、`defaultColor` = `--text-primary`；`primaryShadow/defaultShadow` = none；danger 按钮 `colorError` 系 |
| Table | `headerBg` = `--bg-inset`、`headerColor` = `--text-tertiary`（11px 大写由 CSS `.text-caps` 叠加）、`headerSortActiveBg` = `--bg-active`、`rowHoverBg` = `--bg-hover`、`rowSelectedBg` = `--bg-active`、`borderColor` = `--border-soft`、`footerBg` = `--bg-surface`、`cellPaddingInline` = 12、`cellPaddingBlock` = 7；表头粘性由 CSS 覆写（`position: sticky; top: 0; z-index: var(--z-sticky)`） |
| Menu（侧导航） | `itemHeight` = 32、`itemColor` = `--text-secondary`、`itemHoverBg` = `--bg-hover`、`itemSelectedBg` = `--bg-active`、`itemSelectedColor` = `--text-primary`、`itemBg` = transparent、`subMenuItemBg` = `--bg-surface`、`activeBarWidth` = 2、`activeBarHeight` = 16、`activeBarBorderRadius` = 1、`horizontalItemBorderRadius` = 4；选中左侧 2px accent 条用 `activeBarColor` = `--accent` |
| Modal / Drawer | `contentBg` = `--bg-elevated`、`headerBg` = `--bg-elevated`、`titleColor` = `--text-primary`、`titleFontSize` = 14、`contentPadding` = 24；阴影 CSS 覆盖 `--shadow-overlay` |
| Tabs | `inkBarColor` = `--accent`、`itemColor` = `--text-secondary`、`itemSelectedColor` = `--text-primary`、`itemHoverColor` = `--text-primary`、`horizontalItemGutter` = 24 |
| Segmented | `itemSelectedBg` = `--bg-active`、`itemColor` = `--text-secondary`、`trackBg` = `--bg-inset`、`trackPadding` = 2、`borderRadius` = 4 |
| Steps（Pipeline stepper） | `titleFontSize` = 13、`colorSplit` = `--border-hairline`、finish/wait 图标色走 `colorPrimary`/`--text-muted` |
| Input / Select（含 Form 控件） | `colorBgContainer` = `--bg-inset`（输入井）、`hoverBorderColor` = `--border-strong`、`activeBorderColor` = `--border-focus`、`activeShadow` = `0 0 0 2px var(--accent-border)`；`colorTextPlaceholder` = `--text-muted` |
| Pagination | `itemBg`? 不可用时退化为 CSS 覆写；`itemActiveBg` = `--accent-subtle`、`itemLinkBg`? transparent、`itemColor`? = `--text-secondary` |
| Tag | `defaultBg` = `--bg-elevated`、`defaultColor` = `--text-secondary`；**状态徽标不用 Tag，用自绘 StatusBadge**（色+形状+文字三重编码） |
| Progress | `remainingColor` = `--bg-inset`；训练 epoch 环自绘 |
| Tooltip / Popover / Notification / Message | `colorBgSpotlight` / `colorBgElevated` = `--bg-elevated`，阴影 CSS 覆盖 `--shadow-popover` |
| Form | `labelColor` = `--text-secondary`、`labelFontSize` = 13、`itemMarginBottom` = 16 |

亮色主题：同一张表的亮色列（tokens.css `[data-theme="light"]` 值）生成 `lightTheme`，并配 `theme.algorithm = lightAlgorithm`；暗色配 `darkAlgorithm`。

#### 1.3.2 组件分层策略：AntD 定制 vs 必须自绘

| 层 | AntD 定制（theme + components token + 少量 CSS 覆写） | 必须自绘（Vue 组件，原型为视觉基准） |
|---|---|---|
| 表单输入 | Form / Input / InputNumber / Select / AutoComplete / Radio / Switch / Slider / DatePicker / 紧凑 Select（inspector 内） | — |
| 数据展示 | Table / Pagination / Descriptions / Empty / Tree（文件树可基于 AntD Tree 定制） | **DataTable 外壳**（.data-table 骨架：粘性表头 32px、数值列右对齐 .num、溯源列、空态 160px） |
| 导航 | Menu / Breadcrumb / Tabs / Steps / Dropdown | **AppShell**（侧栏 224px 可折 56：品牌区/项目切换/分组导航/GPU 卡/SSE 指示/用户行；TopBar：面包屑 + SSE pill + 训练 chip + 主题 + 语言） |
| 反馈 | Modal / Drawer / Popconfirm / Message / Notification | **GateBanner**（门禁横幅：3px 竖条 + 大徽标 + 数字原因句 + 下游按钮禁用联动） |
| 上传 | Upload（普通文件上传/files 模块） | **ChunkUploader / UploadQueue / DropZone / ResumeGrid**（分片网格 + 断点续传 + 配额校验） |
| 进度 | Progress（简单场景） | **TrainTrackCard**（训练轨道卡：2px 状态竖条 + epoch 环 + 位次/ETA + 关联 chip）、**QueueRail**（串行队列竖向轨道 + 序号刻度）、**PipelineStepper 运行态** |
| 标注画布 | — | **AnnotationCanvas**（Canvas 2D：底图/缩放/抓手/坐标读数）+ **CanvasToolbar**（工具/显示/缩放三组）+ **AnnotationBox**（source 色相 + confidence 线型双编码）+ **MaskOverlay**（多边形/Mask 独立显隐）+ **PolygonEditor**（顶点增删调）+ **Inspector**（选中框 6 字段检视）+ **SampleStrip**（样本带：缩略图 + source 点 + 置信度条 + 筛选 tab） |
| 图例/血缘 | — | **ProvLegend**（6 色来源图例 + 计数 + 点击筛选）、**ConfidenceLegend**（线型图例，永不与 source 合并）、**LineageChain**（五跳血缘链）、**FingerprintChip**（8 位 mono + hover 全量 + 复制） |
| 状态 | — | **StatusBadge**（四组状态机：运行态/生命周期/门禁/噪声，色+形状+文字）、**GateBadge 大徽标**（pass/fail，h32 pill + 2px 描边 + 12px/600 大写 .08em） |
| 图表 | — | **自绘 SVG 全家桶**：Sparkline / LossChart / PrCurve / ConfusionMatrix / Histogram / TideBars（双向条）/ CalibrationPlot / MiniBars / RoundLadder（轮次收益阶梯）/ Gauge?（用 MetricCard 徽标） |
| 流媒体 | — | **useSse**（组合式：快照→对齐→订阅→丢 seq 重拉）+ **SseStatusPill** + **SseReconnectBanner**（"连接中断，正在重连并拉取快照"）；**MjpegPlayer**（P1 占位组件，M1+M2 不接线） |

#### 1.3.3 暗色基准 + 亮色映射的实现方式

采用**双层并存**，禁止二选一：

1. **CSS 变量层（自绘组件的事实源）**：`frontend/src/styles/tokens.css` 从原型 `assets/tokens.css` **逐字拷贝**（暗色 `:root, [data-theme="dark"]` + 亮色 `[data-theme="light"]` + 原子类 `.num/.text-caps/.card/.focus-ring`），外加从 `assets/app.css` 拆出的自绘组件样式（按 §1.3.2 右列组织为若干 CSS 文件）。`<html data-theme>` 由 ui store 切换并持久化 localStorage（`mf-theme`）。
2. **AntD token 层（组件库）**：`antd-theme.ts` 按 §1.3.1 表生成 `darkTheme`/`lightTheme` 两个 `ThemeConfig`，`<a-config-provider :theme>` 注入。切换时与第 1 层同步（同一 store 动作：`setTheme()` 同时写 `documentElement.dataset.theme` 与 store 中的 antd theme 对象）。
3. **Canvas 画布三档底色**：`--bg-canvas` 支持深黑/中灰/浅灰切换（设置页），Canvas 背景独立 token，标注色与来源色在该背景下均需 WCAG AA（原型设计难点 7）。

#### 1.3.4 图表策略：自绘 SVG（不引入 @antv）

原型 23 屏图表**全部为手写内联 SVG**，且使用了大量规范专属编码：chart 色序 10 色固定顺序、heat 6 阶热力、TIDE 双向条（FP 冷色族/FN 暖色色相分区）、CI 误差带 `--chart-band`、轮次收益阶梯、迷你趋势线 1.5px。AntV/G2/ECharts 的主题体系与 MarkFlow Graphite 令牌（发丝描边、零阴影、tabular nums、11px 轴标签）需要大量覆写且包体积不划算。**决策：图表全部自绘 Vue SVG 组件**（`components/charts/`），数据由 API 返回的 JSON 驱动；`package.json` 不含 `@antv/*` 与 echarts。

### 1.4 autodistill 集成边界细化（二次开发边界）

| 文件 | 职责 | 边界规则 |
|---|---|---|
| `pipeline/ontology.py` | `CaptionOntology` 封装：项目类别字典 → caption 文本映射（prompt 模板：`"a photo of a {cls}"` 或项目自定义）；记录 ontology 版本号入 provenance | 纯数据映射，无模型依赖 |
| `pipeline/autodistill_wrapper.py` | autodistill 引擎封装：Base Model 接口实现登记、`predict(image_path, ontology) -> detections`、结果归一（xyxy 绝对坐标）；**Target Model 训练触发桥接为 M3 能力（本次预留签名，不实现）** | 仅引擎 glue；不碰 DB、不碰文件布局 |
| `pipeline/rex_omni_adapter.py` | **自研** Rex-Omni-3B 适配：模型加载（transformers）、文本提示构造、输出解析为 autodistill 兼容 xyxy（规格 §2.3：Rex-Omni 返回 `[x0,y0,x1,y1]` 与 autodistill 一致，**直接透传**）+ 置信度 | 显存占用估算 FP16 ≈6-8GB；加载/卸载全部经 model_pool |
| `pipeline/sam_adapter.py` | **自研** SAM2.1 适配：输入框/点 → Mask 多边形/RLE；**只做 Mask 精修，不做文本检测**（规格 §12.1）；BBox/Mask 画布独立开关 | 同一时刻仅一个 3B 级模型驻留（8GB 约束） |
| `pipeline/locate_anything_adapter.py` | LocateAnything 备用引擎占位（P1） | **M1+M2 仅留接口签名与 import 占位，不实现、不注册** |
| `inference/weights.py` | 权重定位：本地缓存命中 → ModelScope/hf-mirror 下载 → SHA-256 校验 → 返回路径与指纹 | 校验失败即抛 7002，禁止静默使用 |

**依赖风险控制**：`requirements.txt` 中 autodistill 为可选增强；T04 首个子步骤即验证 `import autodistill` 与 torch/ultralytics 共存。若冲突：`autodistill_wrapper` 切换为"最小自实现"模式——在 `pipeline/` 内定义等价的两个轻抽象（`BaseModel` 协议 + `CaptionOntology` 数据类），主链路零改动（适配层已全部自研，autodistill 仅剩接口外壳）。

### 1.5 GPU 紧缩模式设计（同机 · RTX 4060 Laptop 8GB）

```
模型池（inference/model_pool.py）—— 全局单实例（配置 MODEL_POOL_MODE=global 默认；session 模式为拓扑 B 预留）
├─ load(key, loader_fn)            惰性加载 + 引用计数 + 指纹登记
├─ unload(key, reason)             reason: idle | training_reclaim | manual
├─ idle_reaper                     闲置 MODEL_IDLE_UNLOAD_SECONDS（默认 300s）卸载
├─ acquire_exclusive(reason)       独占上下文管理器（训练专用）：
│    1. 卸载全部已加载推理模型（引用计数归零才允许；有活跃推理会话时等待或按策略强制）
│    2. torch.cuda.empty_cache() + mps_empty_cache()
│    3. 上锁：独占期间拒绝新的推理 load（抛 5003 显存协调中）
│    4. 退出时解锁 + 广播池状态快照
└─ snapshot()                      {loaded:[{key,vram_mb,loaded_at,last_used}], total_mb, used_mb, exclusive_holder}
```

**训练侧紧缩（M3：workers/queue.py + training_runner.py；本次仅建设模型池侧能力）**：
- M1+M2 落地：模型池的加载/卸载/引用计数/闲置回收/快照（供 VLM/SAM 推理与 GPU 卡展示），`acquire_exclusive` 上下文管理器**代码实现并单测覆盖**，但训练侧调用随 M3 接线。
- M3 默认超参收紧：`model_variant` 默认 `n`（可选 s），`batch` 默认 8（8GB 显存），`imgsz` 640，`epochs` 100，`patience` 20；`device` 默认 `cuda:0`，配置开关 `TRAIN_DEVICE=cpu` 全局兜底。
- 启动序列：`acquire_exclusive("training")` → 写 `status=running` → 起 Ultralytics 子进程（`python -m ultralytics ...` 或 API 子进程）→ 每 epoch 解析 `results.csv` 写 `progress` JSON 并推 SSE → 结束/失败/取消 → `release_exclusive()`。
- OOM 降级：`AUTO_CPU_FALLBACK=true` 时，CUDA OOM 首次自动以 `device=cpu` + batch//2 重试一次，SSE 推 `state_change` 通知；仍失败置 `failed`。
- 池状态 SSE：`GET /api/v1/sse/models` 连接即快照（加载列表/显存/独占者），load/unload/exclusive 变更推增量。

### 1.6 模型权重国内镜像策略

| 项 | 设计 |
|---|---|
| 切换开关 | `.env`：`WEIGHT_SOURCE=auto`（默认：ModelScope → hf-mirror 依次尝试）/ `modelscope` / `hf`；`HF_ENDPOINT=https://hf-mirror.com`；`MODELSCOPE_CACHE=storage/weights/modelscope`；`HF_HOME=storage/weights/hf` |
| 缓存布局 | `storage/weights/{sha256[:2]}/{sha256}/<filename>`，符号链接/复制到使用位置；`storage/weights/manifest.json` 登记 {name, url, sha256, size, source, fetched_at} |
| 指纹校验 | 下载后计算 SHA-256 与 manifest 期望值比对，不符即删并抛 7002；模型版本/实验记录落 `pretrained_fingerprint` |
| 首批权重清单 | yolov8n.pt / yolov8s.pt（Ultralytics 自动源，配 `YOLO_CONFIG_DIR`）、rex-omni-3b（ModelScope：`REX-Omni/Rex-Omni-3B` 或等价仓库，具体仓库 ID 在 T04 spike 确认）、sam2.1 hiera large（ModelScope 镜像或官方 GitHub + mirror 下载） |
| 预下载脚本 | `deploy/scripts/fetch-weights.sh`：导出镜像环境变量 → 调 `python -m app.cli weights fetch --all` → 输出指纹清单 |
| 运行时获取 | `inference/weights.py` + `services/model_weight_service.py`：API `POST /api/v1/admin/weights/fetch`（管理员）触发；自动标注/训练启动时按需 ensure |

### 1.7 SSE 快照协议与流式端点

- **端点（M1+M2 实线）**：`/sse/annotation/{task_id}`（自动标注进度流）；（`/sse/training/{task_id}`、`/sse/models`、`/sse/pipeline/{id}` 的训练/流水线事件流随训练队列后移 **M3**，路由在 M1+M2 可注册占位；`/sse/video-inference`、`/sse/active-learning/{pid}`、`/sse/quality/{pid}` 为 P1/P2，**只注册占位路由返回 501，不实现**）。
- M1+M2 期模型池状态可见性：AppShell GPU 卡经轮询模型池快照端点（T04 随 `inference/model_pool.py` 提供的轻量 GET 端点）展示，不依赖 SSE；`/sse/models` 的实时推送（含 training exclusive 事件）随 M3 交付。
- **鉴权**：EventSource 无法带 Header → `?token=<access_token>` query 传递（规格 §11 约定），服务端校验 JWT + 项目成员。
- **协议**（`streaming/events.py`）：事件类型 `snapshot` / `progress` / `state_change` / `done` / `error`；每条事件 JSON `{seq, type, ts, payload}`；连接建立先推 `snapshot`（全量状态），之后增量；15s 心跳（`event: ping`，仅保活）；`seq` 按主题单调递增，客户端检测断档即重连拉快照。
- **连接管理**（`streaming/sse_manager.py`）：注册表 topic→set[Queue]；发布走 asyncio Queue + 后台 task 泵送；断线清理；支持"最后事件缓存"（内存环形缓冲最近 N 条）供重连补位。

### 1.8 Alembic baseline 策略

**决策（用户裁决 2026-10-18 后修订）：一次 baseline revision（`0001_baseline`）覆盖 M1+M2 所需 14 张表**（见 §3.1 清单）。理由：
1. 满足 F-P0-15 验收口径"任意环境 `alembic upgrade head` 从空库重建 schema"；
2. M1+M2 连排开发期避免碎片迁移 revision 噪音；
3. **training_task / training_queue / model_version / pipeline 四表随训练队列与 AutoPipeline 整体后移 M3 revision `0002`**（含 `training_task.experiment_run_id`、`model_version.blind_metrics_json/eval_backend` 等 P1 关联列，与 experiment_run 表一并落地）；M4/M5/M6 新表走 `0003+` 增量 revision，与 §14.1 里程碑对齐，版本链清晰可回滚。

配套规则：`env.py` 配置 `target_metadata = Base.metadata`（`models/__init__.py` 汇总全部 ORM 供 autogenerate 发现）、`version_table='alembic_version'`、`render_as_batch=False`；**禁止手工改库**，一切 DDL 走 autogenerate + 人工复核；业务数据迁移（类别改名/合并）走 `scripts/` + `schema_migration` 表，与 Alembic 分层互不越界（规格 §6.3）。

---

## 2. monorepo 文件列表（相对路径 + 一句话职责）

> 与规格 §2.6 对齐并按 M1+M2 裁剪；**标注 `[P1占位]`/`[P2占位]` 的文件只建空壳或接口签名，不实现业务**（工程师按任务列表施工，占位文件不计入验收）。

### 2.1 backend/（Python + FastAPI）

| 路径 | 职责 |
|---|---|
| `backend/pyproject.toml` | 项目元数据 + 依赖声明 + `[tool.uv]` 镜像配置（ruff/pytest 配置合一；Python 运行环境唯一管理工具 = uv，见 §6.1） |
| `backend/requirements.txt` | M1+M2 运行依赖锁定清单（见 §6.1） |
| `backend/requirements-dev.txt` | pytest/ruff/httpx 等开发依赖 |
| `backend/.env.example` | 全部环境变量样例（DB/JWT/上传/GPU/权重镜像/SSE，含中文注释） |
| `backend/app/main.py` | FastAPI 入口：创建 app、CORS、统一响应/异常中间件、挂载 `/api/v1` 聚合路由与 SSE 端点、lifespan 启动训练调度器与模型池空闲回收 |
| `backend/app/core/config.py` | pydantic-settings 配置：database_url/jwt/upload/storage/gpu/权重镜像/sse |
| `backend/app/core/security.py` | JWT 签发与校验（access/refresh）、bcrypt 密码、RBAC 角色依赖工厂（全局角色 + 项目角色） |
| `backend/app/core/deps.py` | 通用依赖：DB Session、当前用户、项目成员校验、管理员/训练员/审核员/质量工程师守卫 |
| `backend/app/core/errors.py` | 错误码枚举（§8.3）+ 异常类 + 统一 `{code,data,message}` 响应与 HTTP 状态映射处理器 |
| `backend/app/core/logging.py` | 日志格式与级别配置（请求 id 透传） |
| `backend/app/api/v1/router.py` | 聚合各模块路由，统一前缀 `/api/v1` |
| `backend/app/api/v1/auth.py` | §11.1 认证与用户：login/refresh/logout/me、用户 CRUD 与角色分配 |
| `backend/app/api/v1/projects.py` | §11.2 项目与成员：项目 CRUD（锁定 task_type）、成员管理、归档 |
| `backend/app/api/v1/datasets.py` | §11.3 数据集与上传导入导出：数据集 CRUD、分片上传 init/part/complete、标注导入、导出、split、stats、快照 |
| `backend/app/api/v1/files.py` | §11.3 文件管理：目录浏览、上传、下载、配额 |
| `backend/app/api/v1/annotation.py` | §11.4 标注与审核：auto/sam-mask 触发、单图标注读写、nms、submit/review、diff、审核队列 |
| `backend/app/api/v1/categories.py` | §11.4 类别字典：列表/新增/重命名合并禁用（schema_migration 登记） |
| `backend/app/api/v1/training.py` | §11.5 训练：任务创建（入队）/列表/详情/取消/队列视图/指标 —— **[M3占位]**（随训练队列后移，不实现） |
| `backend/app/api/v1/pipeline.py` | §11.6 AutoPipeline：配置 CRUD、run、cancel、duplicate —— **[M3占位]**（随流水线后移，不实现） |
| `backend/app/api/v1/quality.py` | §11.7 金标准最小闭环：golden setup/arbitrate/freeze/状态、回归验证入口（执行随 M3） |
| `backend/app/api/v1/sse.py` | §11.8 SSE 端点：**M1+M2 仅 `/sse/annotation/{task_id}`**；training/models/pipeline 端点随 M3 补齐 |
| `backend/app/api/v1/mjpeg.py` | §11.9 MJPEG：`[P1占位]` 路由注册，视频文件流返回 501 |
| `backend/app/models/base.py` | SQLAlchemy DeclarativeBase + 公共混入（id/created_at/updated_at/deleted_at） |
| `backend/app/models/user.py` | user / role / user_role / refresh_token 四表 ORM |
| `backend/app/models/project.py` | project / project_member 两表 ORM（task_type CHECK） |
| `backend/app/models/dataset.py` | dataset / image / category / schema_migration 四表 ORM |
| `backend/app/models/annotation.py` | annotation / annotation_history 两表 ORM（confidence/provenance/noise_state） |
| `backend/app/models/training.py` | training_task / training_queue / model_version 三表 ORM —— **[M3占位]**（baseline 收缩后随 revision 0002 建表） |
| `backend/app/models/pipeline.py` | pipeline 表 ORM（AutoPipeline 配置与阶段指针）—— **[M3占位]**（随 revision 0002 建表） |
| `backend/app/models/snapshot.py` | dataset_snapshot 表 ORM（指纹冻结） |
| `backend/app/models/golden.py` | golden_set_sample 表 ORM（双盲/仲裁/冻结） |
| `backend/app/models/__init__.py` | 汇总导入全部 ORM（Alembic autogenerate 依赖） |
| `backend/app/schemas/common.py` | 分页参数/响应包 `{code,data,message}` 基类 |
| `backend/app/schemas/auth.py` / `user.py` | 登录/刷新/令牌/用户 DTO |
| `backend/app/schemas/project.py` | 项目/成员 DTO（task_type 枚举锁定） |
| `backend/app/schemas/dataset.py` | 数据集/图片/上传会话/导入/导出/快照/统计 DTO |
| `backend/app/schemas/category.py` | 类别字典 DTO |
| `backend/app/schemas/annotation.py` | 标注/历史/diff/血缘聚合 DTO（xyxy 与归一化两种坐标视图） |
| `backend/app/schemas/training.py` | 训练任务/队列/指标 DTO —— **[M3占位]** |
| `backend/app/schemas/pipeline.py` | 流水线配置/运行状态 DTO —— **[M3占位]** |
| `backend/app/schemas/golden.py` | 金标准/回归报告 DTO |
| `backend/app/schemas/sse.py` | SSE 事件信封与各主题 payload DTO |
| `backend/app/services/auth_service.py` | 登录校验、令牌签发刷新、refresh 吊销 |
| `backend/app/services/user_service.py` | 用户 CRUD、全局角色分配 |
| `backend/app/services/project_service.py` | 项目 CRUD、成员与项目角色、归档、隔离校验 |
| `backend/app/services/dataset_service.py` | 数据集 CRUD、图片注册与统计、split |
| `backend/app/services/category_service.py` | 类别字典、重命名/合并（schema_migration 记录） |
| `backend/app/services/upload_service.py` | 分片上传会话（落盘）、断点续传、合并校验、素材入库 |
| `backend/app/services/file_service.py` | 文件树浏览、下载、类型白名单、磁盘配额 |
| `backend/app/services/import_service.py` | YOLO/YOLO-Seg/COCO/LabelMe 导入 + 类别映射 + provenance=import |
| `backend/app/services/export_service.py` | YOLO/COCO/VOC/CreateML 导出、ZIP、train/val/test 划分、降级警告、快照触发 |
| `backend/app/services/annotation_service.py` | 单图标注读写（JSON 落盘 + DB 索引）、NMS、版本递增 |
| `backend/app/services/auto_annotation_service.py` | VLM 自动标注任务编排（批量预测→过滤→落库→provenance） |
| `backend/app/services/sam_service.py` | SAM2.1 Mask 精修服务 |
| `backend/app/services/review_service.py` | 提交/审核/驳回流转与状态机守卫 |
| `backend/app/services/provenance_service.py` | 血缘明细落盘 + 聚合查询（按图/标签/来源/操作者/类别） |
| `backend/app/services/snapshot_service.py` | 数据集快照：文件级+整体 SHA-256、manifest 落盘、双向审计 |
| `backend/app/services/training_service.py` | 训练任务 CRUD、取消、指标读取 —— **[M3占位]** |
| `backend/app/services/pipeline_service.py` | AutoPipeline 三阶段编排与状态指针 —— **[M3占位]** |
| `backend/app/services/golden_service.py` | 金标准 setup/arbitrate/freeze + 回归验证入口预留（回归执行随 M3 落地，U4） |
| `backend/app/services/model_weight_service.py` | 权重下载/缓存/指纹校验/清单查询 |
| `backend/app/pipeline/autodistill_wrapper.py` | autodistill 引擎封装（BaseModel 接口 + predict + 训练触发桥接；最小自实现兜底） |
| `backend/app/pipeline/rex_omni_adapter.py` | Rex-Omni-3B 自研适配层（xyxy 透传 + 置信度） |
| `backend/app/pipeline/sam_adapter.py` | SAM2.1 自研适配层（框/点 → Mask，仅精修） |
| `backend/app/pipeline/ontology.py` | CaptionOntology 类别文本映射与版本号 |
| `backend/app/pipeline/locate_anything_adapter.py` | `[P1占位]` LocateAnything 备用引擎接口签名 |
| `backend/app/inference/model_pool.py` | 模型池：惰性加载/引用计数/闲置卸载/训练前显存回收/快照 |
| `backend/app/inference/predictor.py` | 统一推理入口（检测/分割，屏蔽适配层差异） |
| `backend/app/inference/weights.py` | 权重定位：缓存→镜像下载→SHA-256 校验 |
| `backend/app/workers/queue.py` | 训练串行调度器：单消费者、位次管理、取消、崩溃恢复扫描 —— **[M3占位]** |
| `backend/app/workers/training_runner.py` | Ultralytics 子进程执行：参数组装、进度解析、取消杀进程、指标提取 —— **[M3占位]** |
| `backend/app/workers/pipeline_runner.py` | AutoPipeline 三阶段执行器（复用 services，写阶段指针）—— **[M3占位]** |
| `backend/app/workers/task_runner.py` | 通用后台任务执行器（自动标注/SAM/导入/导出，线程池 + 进度回调）—— **M1+M2 实线** |
| `backend/app/streaming/sse_manager.py` | SSE 连接管理、心跳、快照重建、seq 序号 |
| `backend/app/streaming/events.py` | 事件类型与 payload 定义 |
| `backend/app/storage/layout.py` | 分层目录约定（projects/datasets/uploads/weights/training）与路径安全 |
| `backend/app/storage/chunk_store.py` | 分片存储与合并（原子 rename、损坏分片检测） |
| `backend/app/storage/annotation_store.py` | 标注内容 JSON 落盘 + annotation_path 索引 + 版本文件管理 |
| `backend/app/utils/ids.py` | ID 生成（upload_id/task_id）、短指纹格式化 |
| `backend/app/utils/geo.py` | 坐标互转核心：xyxy↔xywh、绝对↔归一化、多边形简化 |
| `backend/app/utils/hashing.py` | 文件/字节流 SHA-256、MD5 |
| `backend/app/cli.py` | CLI 入口：**M1+M2 建 `db init`/`weights fetch` 子命令**；`pipeline run` 子命令随 M3 补齐（F-P0-16 CLI 批处理入口） |
| `backend/migrations/alembic.ini` | Alembic 配置（脚本位置、日志、时区） |
| `backend/migrations/env.py` | Alembic 运行环境（连库、target_metadata、离线/在线模式） |
| `backend/migrations/script.py.mako` | 迁移脚本模板 |
| `backend/migrations/versions/0001_baseline.py` | **一次 baseline**：M1+M2 所需 14 张表 DDL |
| `backend/scripts/init_db.py` | 初始化：建库（如缺）+ `alembic upgrade head` + 种子角色与管理员 |
| `backend/tests/conftest.py` | pytest fixture：测试库、临时 storage、令牌 |
| `backend/tests/test_auth.py` 等 | 按模块的 unit/integration 测试（T02~T05 各自补齐） |

### 2.2 frontend/（Vue3 + Vite + TS + Ant Design）

| 路径 | 职责 |
|---|---|
| `frontend/package.json` | 依赖声明（见 §6.2）+ scripts（dev/build/test） |
| `frontend/vite.config.ts` | Vite 配置：`@` 别名、AntD 按需/全量引入策略、dev 代理 `/api` → 后端 |
| `frontend/tsconfig.json` / `tsconfig.node.json` | TS 配置（strict） |
| `frontend/index.html` | 入口 HTML（1440 viewport、主题预置脚本防闪白） |
| `frontend/.env.example` | `VITE_API_BASE` 等前端环境变量 |
| `frontend/src/main.ts` | 应用挂载：AntD ConfigProvider（主题）、Pinia、Router、全局消息组件 |
| `frontend/src/App.vue` | 根组件：主题提供者 + 路由出口 + 全局 SSE 重连横幅挂载点 |
| `frontend/src/styles/tokens.css` | **从原型 tokens.css 逐字拷贝**：MarkFlow Graphite 令牌（暗色基准 + 亮色映射 + 原子类） |
| `frontend/src/styles/antd-theme.ts` | AntD ThemeConfig 生成：§1.3.1 映射表的 darkTheme/lightTheme 双主题 |
| `frontend/src/styles/global.css` | 全局 reset、滚动条、`.num/.text-caps` 复用、AntD 覆写（表头粘性、阴影清零等） |
| `frontend/src/styles/components.css` | 自绘组件样式（从原型 app.css 按组件拆出：壳层/控件/徽标/表格/指标卡/门禁/轨道/工作台/审核/图表/血缘/上传） |
| `frontend/src/i18n/index.ts` | vue-i18n 实例：语言包注册、fallback、AntD locale 联动（T01） |
| `frontend/src/locales/zh-CN.ts` | 中文语言包骨架（全站文案 key → 中文；T01 建骨架，T03/T04 填充） |
| `frontend/src/locales/en-US.ts` | 英文语言包骨架（按原型 +30% 长度预留；T01 建骨架，T03/T04 填充） |
| `frontend/src/router/index.ts` | 路由表 + 登录守卫 + 项目上下文路由（`/projects/:pid/...`）；默认落地项目列表（Cockpit 为 M3） |
| `frontend/src/api/client.ts` | axios 实例：baseURL、令牌注入、统一响应解包与错误码提示 |
| `frontend/src/api/auth.ts` / `users.ts` | 认证与用户 API |
| `frontend/src/api/projects.ts` | 项目与成员 API |
| `frontend/src/api/datasets.ts` | 数据集/上传/导入/导出/快照/统计 API |
| `frontend/src/api/files.ts` | 文件管理 API |
| `frontend/src/api/categories.ts` | 类别字典 API |
| `frontend/src/api/annotation.ts` | 自动标注/标注读写/NMS/提交/审核/diff/血缘 API |
| `frontend/src/api/training.ts` | 训练任务/队列/指标 API —— **[M3占位]** |
| `frontend/src/api/pipeline.ts` | AutoPipeline API —— **[M3占位]** |
| `frontend/src/api/quality.ts` | 金标准/回归 API |
| `frontend/src/api/sse.ts` | SSE 连接封装（EventSource + token query + 快照/seq 处理） |
| `frontend/src/api/types.ts` | 全站 TS 类型（与 backend/schemas 对齐，§3.5 策略） |
| `frontend/src/stores/auth.ts` | 登录态、令牌、当前用户与角色 |
| `frontend/src/stores/ui.ts` | 主题（暗/亮）、**语言（中/EN，与 i18n 联动）**、侧栏折叠、密度（T01 建立） |
| `frontend/src/stores/project.ts` | 当前项目上下文与成员角色 |
| `frontend/src/stores/dataset.ts` | 数据集列表/当前数据集/上传队列状态 |
| `frontend/src/stores/annotation.ts` | 标注工作台状态（当前图/标注集/工具/选择/保存态） |
| `frontend/src/stores/training.ts` | 训练队列快照与 SSE 增量合并 —— **[M3占位]** |
| `frontend/src/stores/pipeline.ts` | 流水线配置与运行态 —— **[M3占位]** |
| `frontend/src/components/layout/AppShell.vue` | 应用壳：侧导航（分组/计数 chip/折叠）+ TopBar + GPU 卡（轮询显存与模型池摘要，SSE 版随 M3）+ SSE 指示 |
| `frontend/src/components/layout/PageHeader.vue` | 页头（标题 20/600 + 面包屑 + 右侧操作区） |
| `frontend/src/components/layout/ProjectSwitcher.vue` | 顶栏/侧栏项目切换（任务类型徽标） |
| `frontend/src/components/canvas/AnnotationCanvas.vue` | Canvas 2D 画布：底图渲染、缩放平移、框/多边形/Mask 绘制编辑、坐标读数 |
| `frontend/src/components/canvas/CanvasToolbar.vue` | 浮动工具栏：工具组/显示组（BBox/Mask 独立开关）/缩放组 + 快捷键 tooltip |
| `frontend/src/components/canvas/AnnotationBox.vue` | 单个标注框：source 色相描边 + confidence 线型（实/虚/斜纹）+ 选中手柄 |
| `frontend/src/components/canvas/MaskOverlay.vue` | Mask/多边形覆盖层（独立显隐、低置信斜纹填充） |
| `frontend/src/components/canvas/PolygonEditor.vue` | 多边形顶点增删/拖动 |
| `frontend/src/components/canvas/Inspector.vue` | 选中标注检视器（6 字段 + provenance 摘要 + 血缘抽屉入口） |
| `frontend/src/components/canvas/SampleStrip.vue` | 样本带：缩略图局部放大裁切、source 点、置信度条、筛选 tab |
| `frontend/src/components/uploader/ChunkUploader.vue` | 分片上传编排：init→并发分片→complete，进度与断点 |
| `frontend/src/components/uploader/UploadQueue.vue` | 传输队列（多文件串/并行、暂停重试） |
| `frontend/src/components/uploader/DropZone.vue` | 拖放区 + 白名单/配额前端校验 |
| `frontend/src/components/uploader/ResumeGrid.vue` | 分片网格可视化（已传/缺失/校验失败分片态） |
| `frontend/src/components/sse/useSse.ts` | SSE 组合式函数：连接→快照→对齐→订阅→丢 seq 重拉→指数退避重连 |
| `frontend/src/components/sse/SseStatusPill.vue` | SSE 连接态指示（已连接/重连中/中断） |
| `frontend/src/components/sse/SseReconnectBanner.vue` | 断线横幅："连接中断，正在重连并拉取快照" |
| `frontend/src/components/provenance/ProvLegend.vue` | 6 色来源图例（圆点+计数+点击筛选+全选/仅此） |
| `frontend/src/components/provenance/ConfidenceLegend.vue` | 置信度线型图例（≥0.7/0.4–0.7/<0.4） |
| `frontend/src/components/provenance/LineageChain.vue` | 五跳血缘链渲染（来源/模型/参数/操作者/时间） |
| `frontend/src/components/provenance/FingerprintChip.vue` | 指纹 chip（列表 8 位 mono，详情全量 + 复制） |
| `frontend/src/components/status/StatusBadge.vue` | 四组状态徽标（色+形状+文字三重编码） |
| `frontend/src/components/status/GateBadge.vue` | 门禁 pass/fail 大徽标 |
| `frontend/src/components/status/GateBanner.vue` | 门禁横幅（hero/inline，下游按钮禁用联动） |
| `frontend/src/components/status/TrainTrackCard.vue` | 训练轨道卡（状态竖条/epoch 环/位次 ETA/关联 chip）—— **[M3占位]** |
| `frontend/src/components/status/QueueRail.vue` | 串行队列竖向轨道与序号刻度 —— **[M3占位]** |
| `frontend/src/components/charts/*.vue` | 自绘 SVG 图表：**M1+M2 交付 Sparkline / Histogram / MiniBars**（质量分布/置信度分布/迷你趋势）；LossChart / PrCurve / ConfusionMatrix / TideBars / CalibrationPlot / RoundLadder 随 M3/M5 补齐 |
| `frontend/src/components/common/MetricCard.vue` | 指标卡（标签/大数字/CI 行/迷你趋势/门槛徽标/hero/compact 变体） |
| `frontend/src/components/common/DataTable.vue` | 数据表外壳（AntD a-table + 设计系统骨架与数值列规范） |
| `frontend/src/components/common/EmptyState.vue` | 空态（160px：大写标题 + 一句 + ghost 按钮） |
| `frontend/src/components/mjpeg/MjpegPlayer.vue` | `[P1占位]` MJPEG 播放器组件壳 |
| `frontend/src/views/LoginView.vue` | 登录（单卡居中、角色切换演示、主题切换、中/EN 切换） |
| `frontend/src/views/CockpitView.vue` | 总览：六项门槛红绿灯 + 待办 + 血缘事件流 —— **[M3占位]**（M1+M2 默认落地项目列表） |
| `frontend/src/views/ProjectListView.vue` | 项目列表（任务类型徽标/隔离态/归档/筛选） |
| `frontend/src/views/ProjectNewView.vue` | 新建项目向导（3 步 + 任务类型锁定卡） |
| `frontend/src/views/DatasetView.vue` | 数据集详情（样本网格/分布/长尾/脏数据/导出/导入映射弹窗） |
| `frontend/src/views/UploadView.vue` | 上传管理（拖放/队列/分片网格/历史上传） |
| `frontend/src/views/FilesView.vue` | 文件管理（目录树/预览/指纹/占用） |
| `frontend/src/views/AutoAnnotateView.vue` | 自动标注（引擎选择/ontology 映射/阈值 NMS/作用范围/预跑/历史） |
| `frontend/src/views/AnnotationView.vue` | 标注工作台（三栏：样本带/画布/标注列表+检视器） |
| `frontend/src/views/ReviewView.vue` | 审核台（双栏 diff/差异账本/驳回原因/批量通过） |
| `frontend/src/views/GoldenSetView.vue` | 金标准与回归门禁（双盲进度/覆盖/门禁报告） |
| `frontend/src/views/TrainingView.vue` | 训练队列（串行轨道/配置表单/loss/日志/SSE 态）—— **[M3占位]** |
| `frontend/src/views/PipelineView.vue` | AutoPipeline（三步 stepper/配置摘要/运行日志/产物审计）—— **[M3占位]** |
| `frontend/src/views/EvaluationView.vue` | 评估报告 —— **[M3占位]**（mAP+CI/PR/混淆矩阵/TIDE/ECE 随 M3/M5） |
| `frontend/src/utils/coords.ts` | 前端坐标互转（屏幕↔图像绝对↔归一化） |
| `frontend/src/utils/format.ts` | 数字/时间/指纹格式化（tabular 对齐） |
| `frontend/src/utils/shortcuts.ts` | 画布快捷键注册（V/R/P/空格/Del/1-6） |
| `frontend/tests/` | Vitest 组件与单测（坐标互转/图例编码/sse 合并为必测） |

### 2.3 deploy/ 与根目录

| 路径 | 职责 |
|---|---|
| `deploy/docker/compose.yml` | 拓扑 A 开发编排：PostgreSQL 15+（卷持久化）+ 可选 backend/frontend 容器；**默认只起 DB，后端本机跑（GPU 直连）** |
| `deploy/docker/backend.Dockerfile` | 后端镜像（Python 3.13-slim + CUDA 基础二选一注释） |
| `deploy/docker/frontend.Dockerfile` | 前端镜像（node build + nginx serve） |
| `deploy/scripts/init-storage.sh` | storage 分层目录初始化（projects/weights/training/uploads） |
| `deploy/scripts/fetch-weights.sh` | 权重预下载（**M1+M2：Rex-Omni / SAM2.1 权重**；YOLO 预训练权重随 M3 追加） |
| `README.md` | 项目说明：快速开始（DB 容器 → 后端 → 前端）、目录导览、镜像源说明 |
| `.gitignore` | 忽略 storage/、node_modules/、__pycache__/、.env 等 |
| `.env.example` | 根级共享环境变量样例（指向 backend/.env.example 说明） |

---

## 3. 数据结构与接口

### 3.1 ORM 模型清单与建表批次

**一次 baseline（0001）覆盖以下 14 张表**（命名与规格 §10 DDL 逐列对齐；时间类型 `TIMESTAMPTZ`；JSON 用 `JSONB`；枚举语义 `TEXT + CHECK`；逻辑删除 `deleted_at`；注释经 `comment=` 落 `COMMENT ON COLUMN`）：

| # | 表 | 归属 ORM 文件 | 批次 | 关键列（规格 §10） |
|---|---|---|---|---|
| 1 | `user` | models/user.py | M1 | username/password_hash/display_name/email/status |
| 2 | `role` | models/user.py | M1 | code（ANNOTATOR/REVIEWER/TRAINER/QUALITY_ENGINEER/ADMIN） |
| 3 | `user_role` | models/user.py | M1 | user_id+role_id 唯一 |
| 4 | `refresh_token` | models/user.py | M1 | token_hash(sha256)/expires_at/revoked |
| 5 | `project` | models/project.py | M1 | **task_type 创建锁定**（detection/segmentation）/status/storage_path/owner |
| 6 | `project_member` | models/project.py | M1 | project_id+user_id 唯一、role_code（项目内角色优先） |
| 7 | `dataset` | models/dataset.py | M1 | kind(image/video/labelme)/split_ratio/status |
| 8 | `image` | models/dataset.py | M1 | file_path/width/height/md5/split/annotation_path/**annotation_status**/annotation_version/provenance_json/**is_golden** |
| 9 | `category` | models/dataset.py | M1 | project_id+name 唯一、color、enabled |
| 10 | `schema_migration` | models/dataset.py | M2 | from_schema/to_schema/migration_map/operator_id |
| 11 | `annotation` | models/annotation.py | M2 | shape_type/geometry_json(归一化)/confidence/source/nms_applied/hidden/creator_id/provenance_json/noise_state |
| 12 | `annotation_history` | models/annotation.py | M2 | version/operator_id/action(submit/review_pass/review_reject/modify)/diff_json/reject_reason |
| 13 | `training_task` | **M3 · revision 0002** | models/training.py | model_family(v8/v11/v26)/variant/pretrained/epochs/batch/imgsz/device/patience/hyperparams_json/status/progress/metrics_json/log_path/output_path/pid/dataset_snapshot_id/random_seed/noise_aware |
| 14 | `training_queue` | **M3 · revision 0002** | models/training.py | task_id 唯一/position/priority/status(waiting/running/done/cancelled) |
| 15 | `model_version` | **M3 · revision 0002** | models/training.py | version/family/format(pt)/weight_path/metrics_snapshot/note |
| 16 | `pipeline` | **M3 · revision 0002** | models/pipeline.py | ontology_json/annotator_engine/conf_threshold/split_ratio/训练超参/noise_aware/status/stage/output_dataset_id/training_task_id |
| 17 | `dataset_snapshot` | M2 | models/snapshot.py | version/fingerprint(CHAR64)/file_fingerprints_json/schema_version/manifest_path |
| 18 | `golden_set_sample` | M2 | models/golden.py | annotator_a/b/arbitrated_by/kappa/status(draft/arbitrated/frozen)/frozen_at |

> 注（用户裁决 2026-10-18）：编号 13-16 原按"AutoPipeline 后段落 M1"暂定提前建表，现随训练队列与 AutoPipeline 整体后移，**改入 M3 revision 0002**；P1/P2 表（video_task、active_learning_recommendation、annotator_agreement、error_analysis、noise_filter_result、experiment_run、failure_case、deployment）不进 0001，M4/M5/M6 各自 revision。
> `training_task.experiment_run_id` 与 `model_version.blind_metrics_json/eval_backend` 等 P1 关联列：随 0002 revision 与 experiment_run 表一并添加（避免悬空外键）。
> `dataset_snapshot`（#17）保留在 0001：T03 多格式导出需触发快照指纹（F-P0-07）；`golden_set_sample`（#18）保留在 0001：T04 金标准集管理需要；`schema_migration`（#10）保留在 0001：T03 导入类别映射与 T04 类别重命名/合并的业务迁移记录需要（规格 §6.3）。

### 3.2 ORM 类图（数据模型）

```mermaid
classDiagram
    direction LR
    class BaseMixin {
        <<mixin>>
        +datetime created_at
        +datetime updated_at
        +datetime deleted_at
    }
    class User {
        +int id
        +str username
        +str password_hash
        +str display_name
        +str email
        +int status
    }
    class Role {
        +int id
        +str code
        +str name
    }
    class UserRole {
        +int id
        +int user_id
        +int role_id
    }
    class RefreshToken {
        +int id
        +int user_id
        +str token_hash
        +datetime expires_at
        +bool revoked
    }
    class Project {
        +int id
        +str name
        +str task_type
        +int status
        +str storage_path
        +int owner_user_id
    }
    class ProjectMember {
        +int id
        +int project_id
        +int user_id
        +str role_code
    }
    class Dataset {
        +int id
        +int project_id
        +str name
        +str kind
        +str source_path
        +int file_count
        +int annotation_count
        +str split_ratio
        +int status
    }
    class Image {
        +int id
        +int dataset_id
        +str filename
        +str file_path
        +int width
        +int height
        +int file_size
        +str md5
        +str split
        +str annotation_path
        +str annotation_status
        +int annotation_version
        +JSONB provenance_json
        +bool is_golden
    }
    class Category {
        +int id
        +int project_id
        +str name
        +str supercategory
        +str color
        +bool enabled
    }
    class SchemaMigration {
        +int id
        +int project_id
        +JSONB from_schema
        +JSONB to_schema
        +JSONB migration_map
        +int operator_id
    }
    class Annotation {
        +int id
        +int image_id
        +int category_id
        +str shape_type
        +JSONB geometry_json
        +float confidence
        +str source
        +bool nms_applied
        +bool hidden
        +int creator_id
        +JSONB provenance_json
        +str noise_state
    }
    class AnnotationHistory {
        +int id
        +int image_id
        +int version
        +int operator_id
        +str action
        +JSONB diff_json
        +str reject_reason
    }
    class DatasetSnapshot {
        +int id
        +int dataset_id
        +int version
        +str fingerprint
        +JSONB file_fingerprints_json
        +int schema_version
        +str manifest_path
    }
    class TrainingTask {
        <<M3 · revision 0002>>
        +int id
        +int project_id
        +int dataset_id
        +str name
        +str model_family
        +str model_variant
        +str pretrained
        +int epochs
        +int batch
        +int imgsz
        +str device
        +int patience
        +JSONB hyperparams_json
        +str status
        +JSONB progress
        +JSONB metrics_json
        +str log_path
        +str output_path
        +int pid
        +int dataset_snapshot_id
        +int random_seed
        +bool noise_aware
    }
    class TrainingQueue {
        <<M3 · revision 0002>>
        +int id
        +int task_id
        +int position
        +int priority
        +str status
    }
    class ModelVersion {
        <<M3 · revision 0002>>
        +int id
        +int project_id
        +int task_id
        +str version
        +str family
        +str format
        +str weight_path
        +JSONB metrics_snapshot
    }
    class Pipeline {
        <<M3 · revision 0002>>
        +int id
        +int project_id
        +str name
        +int input_dataset_id
        +JSONB ontology_json
        +str annotator_engine
        +float conf_threshold
        +str split_ratio
        +str model_family
        +str model_variant
        +int epochs
        +int batch
        +int imgsz
        +str device
        +bool noise_aware
        +str status
        +str stage
        +int output_dataset_id
        +int training_task_id
    }
    class GoldenSetSample {
        +int id
        +int project_id
        +int image_id
        +int annotator_a_id
        +int annotator_b_id
        +int arbitrated_by
        +float kappa
        +str status
        +datetime frozen_at
    }

    User <|-- BaseMixin
    Project <|-- BaseMixin
    Dataset <|-- BaseMixin
    Image <|-- BaseMixin
    Category <|-- BaseMixin
    Annotation <|-- BaseMixin
    SchemaMigration <|-- BaseMixin
    TrainingTask <|-- BaseMixin
    ModelVersion <|-- BaseMixin
    Pipeline <|-- BaseMixin

    User "1" --> "0..*" UserRole
    Role "1" --> "0..*" UserRole
    User "1" --> "0..*" RefreshToken
    User "1" --> "0..*" Project : owner
    Project "1" --> "0..*" ProjectMember
    User "1" --> "0..*" ProjectMember
    Project "1" --> "0..*" Dataset
    Project "1" --> "0..*" Category
    Project "1" --> "0..*" SchemaMigration
    Dataset "1" --> "0..*" Image
    Image "1" --> "0..*" Annotation
    Category "1" --> "0..*" Annotation
    Image "1" --> "0..*" AnnotationHistory
    Dataset "1" --> "0..*" DatasetSnapshot
    DatasetSnapshot "1" --> "0..*" TrainingTask : 绑定(不可变)
    Project "1" --> "0..*" TrainingTask
    TrainingTask "1" --> "0..1" TrainingQueue
    Project "1" --> "0..*" ModelVersion
    Project "1" --> "0..*" Pipeline
    Pipeline "0..*" --> "1" Dataset : input_dataset
    Pipeline "0..1" --> "1" Dataset : output_dataset
    Pipeline "0..1" --> "1" TrainingTask : 入队
    Project "1" --> "0..*" GoldenSetSample
    GoldenSetSample "0..*" --> "1" Image
```

### 3.3 Alembic 版本链策略

见 §1.8（一次 baseline）。落地细节：
- `migrations/versions/0001_baseline.py`：由 autogenerate 生成后人工复核（确认 CHECK 约束、JSONB、注释、索引齐全），down_revision=None，**覆盖 §3.1 的 14 张 M1+M2 表**；
- **0002（M3）**：training_task / training_queue / model_version / pipeline 四表 + `training_task.experiment_run_id`、`model_version.blind_metrics_json/eval_backend` 等 P1 关联列（与 experiment_run 表一并落地）；
- 后续 M4/M5/M6 变更：`alembic revision --autogenerate -m "<描述>"` → 人工复核 → 纳入版本链；
- `scripts/init_db.py`：连接容器 PostgreSQL → 执行 `alembic upgrade head` → 种子 5 角色 + 管理员用户（首次）；
- CI/验收：空库执行 `alembic upgrade head` 后对照 §3.1 清单校验 14 表存在（T02 验收点）。

### 3.4 Pydantic DTO 契约要点（按 §11 端点分组）

统一约定：响应包 `ApiResponse[T] = {code:int, data:T, message:str}`；`code=0` 成功；请求 DTO 用 `model_config = ConfigDict(extra="forbid")`；时间一律 ISO 8601 UTC；ID 为 int；大枚举用 `str` + Literal。

| 端点组 | 核心请求 DTO | 核心响应 DTO | 契约要点 |
|---|---|---|---|
| §11.1 认证 | `LoginRequest{username,password}`、`RefreshRequest{refresh_token}` | `TokenPair{access_token,refresh_token,token_type,expires_in}`、`UserMe{id,username,display_name,global_roles[],projects[{project_id,role_code}]}` | access 30min / refresh 7d；logout 吊销 refresh（revoked=true） |
| §11.2 项目 | `ProjectCreate{name,description,task_type}`、`MemberAdd{user_id,role_code}` | `ProjectOut{id,name,task_type,status,storage_path,owner_user_id,created_at}`、`MemberOut{user_id,display_name,role_code}` | **task_type 仅创建时可设，之后任何接口不可改**（F-P0-01） |
| §11.3 数据集 | `DatasetCreate{name,kind}`、`UploadInitRequest{filename,file_size,chunk_size,md5}`、`ImportRequest{format,path,mapping,split}`、`ExportRequest{formats[],scope,split_ratio,name}`、`SnapshotCreate{}` | `UploadInitResponse{upload_id,chunk_size,uploaded_parts[]}`、`DatasetOut{...,file_count,annotation_count,stats}`、`ImageOut{id,filename,width,height,split,annotation_status,is_golden,thumb_url}`、`SnapshotOut{id,version,fingerprint,manifest_path}` | 上传 init 幂等（同 filename+size 返回已传 parts）；导入格式枚举 yolo/yolo_seg/coco/voc/labelme；导出触发快照指纹（F-P0-07） |
| §11.4 标注审核 | `AutoAnnotateRequest{engine,ontology,category_ids,conf_threshold,nms_iou,image_ids?}`、`AnnotationSaveRequest{shapes[AnnotationShape]}`、`ReviewRequest{action,reject_reason?}` | `AnnotationShape{id,category_id,shape_type,geometry,confidence,source,hidden,nms_applied,noise_state,provenance}`、`AnnotationHistoryOut{version,action,operator_id,diff_json,reject_reason,created_at}`、`DiffOut{from_version,to_version,added[],removed[],modified[]}`、`ProvenanceAggregate{by,items[{key,count}]}` | geometry 双视图：`geometry`（绝对 xyxy/多边形像素坐标，画布用）+ `geometry_norm`（归一化，存储用）；reject_reason 驳回必填 |
| §11.5 训练 | `TrainingTaskCreate{dataset_id,dataset_snapshot_id?,model_family,model_variant,pretrained?,epochs,batch,imgsz,device,patience?,random_seed?,noise_aware}` | `TrainingTaskOut{...,status,progress{current_epoch,total_epochs,loss},queue_position}`、`QueueView{running:Task|null,queued[Task]}`、`TaskMetrics{mAP50,mAP50_95,precision,recall,f1}` | **M3**：创建即入队（status=queued）；device 默认 cuda:0；metrics 来自 results.csv 解析 |
| §11.6 流水线 | `PipelineCreate{name,input_dataset_id,ontology_json,annotator_engine,conf_threshold,split_ratio,model_family,model_variant,pretrained?,epochs,batch,imgsz,device,patience?,noise_aware}` | `PipelineOut{...,status,stage,output_dataset_id,training_task_id,error_message}` | **M3**：run 仅 draft/running 外可触发；执行中不可编辑 |
| §11.7 金标准 | `GoldenSetupRequest{image_ids[],annotator_a_id,annotator_b_id}`、`ArbitrateRequest{}`、`FreezeRequest{}`、`RegressionRequest{change_type,model_version_id?,config_snapshot}` | `GoldenSampleOut{...,status,kappa}`、 `GoldenStatusOut{total,per_category_coverage,draft/arbitrated/frozen counts}`、`RegressionReport{change_type,ap,ap_ci,mcnemar_p,conclusion}` | 回归验证要求 QUALITY_ENGINEER/TRAINER；conclusion ∈ pass/fail；**M1+M2 仅入口预留，执行随 M3（U4）** |
| §11.8 SSE | — | `SseEnvelope{seq,type,ts,payload}`；type ∈ snapshot/progress/state_change/done/error | 见 §1.7；token 走 query；**M1+M2 仅 annotation 主题，training/models/pipeline 随 M3** |
| §11.9 MJPEG | — | — | `[P1占位]` 501 |

### 3.5 前后端 TS types 对齐策略

1. **单一事实源**：`backend/app/schemas/*.py`；`frontend/src/api/types.ts` 为**手工镜像**（同名同字段，PascalCase 接口名 = DTO 名，字段 camelCase = snake_case 自动约定由 axios 拦截器统一转换）。
2. **命名映射规则**：后端 snake_case ↔ 前端 camelCase（axios 请求/响应拦截器全局 `humps` 式转换，手写两个函数，不引第三方库）；枚举值字符串两端字面一致（如 `annotation_status` 五态）。
3. **防漂移**：T02 起在 `backend/tests/test_contract.py` 维护"DTO 字段清单"快照测试（重要 DTO 字段名/类型断言），前端 CI 跑 `vue-tsc --noEmit`；PR 检查清单含"DTO 变更同步 types.ts"。
4. **坐标类型**：`geometry` 类型在 TS 侧为可辨识联合（`{type:'box',xyxy:[x,y,x,y]} | {type:'polygon',points:[[x,y]...]} | {type:'mask',rle|polygons}`），与 `utils/geo.py` 转换函数一一对应。

### 3.6 服务/适配器/执行器类图（后端非 ORM 层）

```mermaid
classDiagram
    direction TB
    class AuthService {
        +login(username, password, db) TokenPair
        +refresh(refresh_token, db) TokenPair
        +logout(token, db) void
        +me(user_id, db) UserMe
    }
    class ProjectService {
        +create(owner_id, dto, db) Project
        +list_for_user(user_id, db) Project[]
        +get_checked(project_id, user_id, db) Project
        +add_member(project_id, dto, db) Member
        +archive(project_id, db) void
    }
    class DatasetService {
        +create(project_id, dto, db) Dataset
        +list(project_id, db) Dataset[]
        +register_images(dataset_id, files, db) Image[]
        +stats(dataset_id, db) DatasetStats
        +set_split(dataset_id, ratio, db) void
    }
    class UploadService {
        +init(dataset_id, req, db) UploadInitResponse
        +save_part(upload_id, part_no, bytes, db) PartAck
        +complete(upload_id, db) UploadResult
        +list_parts(upload_id) int[]
    }
    class ImportService {
        +import_annotations(dataset_id, req, db) ImportResult
        +build_class_mapping(project_id, source_names) MappingUI
    }
    class ExportService {
        +export(dataset_id, req, db) ExportResult
        +to_yolo(dataset_id, out_dir, ratio) void
        +to_coco(dataset_id, out_path) void
        +to_voc(dataset_id, out_dir) void
    }
    class AnnotationService {
        +get_image_annotations(image_id, db) AnnotationSet
        +save(image_id, dto, operator_id, db) SaveResult
        +apply_nms(image_id, iou, db) NmsResult
        +diff(image_id, from_v, to_v, db) Diff
    }
    class AutoAnnotationService {
        +create_task(dataset_id, dto, operator_id, db) TaskId
        +execute(task_id) void
        -write_provenance(image_id, model, params) void
    }
    class SamService {
        +refine_mask(image_id, box_or_points, db) MaskResult
    }
    class ReviewService {
        +submit(image_id, operator_id, db) void
        +review(image_id, dto, operator_id, db) void
        +queue(project_id, db) Image[]
    }
    class ProvenanceService {
        +record(kind, payload, db) void
        +by_image(image_id, db) Lineage
        +aggregate(project_id, by, db) Aggregate
    }
    class SnapshotService {
        +create(dataset_id, operator_id, db) Snapshot
        +get(snapshot_id, db) Snapshot
        +audit_by_model(model_version_id, db) Snapshot[]
    }
    class TrainingService {
        <<M3>>
        +create(project_id, dto, db) TrainingTask
        +cancel(task_id, db) void
        +metrics(task_id, db) Metrics
    }
    class PipelineService {
        <<M3>>
        +create(project_id, dto, db) Pipeline
        +run(pipeline_id, db) void
        +cancel(pipeline_id, db) void
    }
    class GoldenService {
        +setup(project_id, dto, db) void
        +arbitrate(sample_id, db) void
        +freeze(sample_id, db) void
        +regression(project_id, dto, db) RegressionReport
    }
    class ModelWeightService {
        +ensure(name) WeightRef
        +fetch_all() Manifest
        +fingerprint(path) str
    }
    class ModelPool {
        <<singleton>>
        +load(key, loader_fn) Handle
        +unload(key, reason) void
        +acquire_exclusive(reason) Context
        +snapshot() PoolSnapshot
    }
    class Predictor {
        +detect(image, ontology, params) Detections
        +segment(image, prompts, params) Masks
    }
    class RexOmniAdapter {
        +load(device) void
        +predict(image, ontology) Detections
        +unload() void
    }
    class SamAdapter {
        +load(device) void
        +refine(image, boxes_or_points) Masks
        +unload() void
    }
    class AutodistillWrapper {
        +predict(image_path, ontology) Detections
        +trigger_training(target_cfg) void
    }
    class CaptionOntology {
        +str version
        +to_prompts() str[]
    }
    class QueueScheduler {
        <<M3>>
        +start() void
        +enqueue(task_id) void
        +cancel(task_id) void
        +recover_on_boot() void
    }
    class TrainingRunner {
        <<M3>>
        +run(task_id) void
        -parse_results_csv(path) Metrics
    }
    class PipelineRunner {
        <<M3>>
        +execute(pipeline_id) void
        -stage_annotate() void
        -stage_build_dataset() void
        -stage_enqueue_training() void
    }
    class TaskRunner {
        +submit(fn, on_progress) TaskId
        +status(task_id) TaskStatus
    }
    class SseManager {
        +subscribe(topic) Queue
        +publish(topic, type, payload) void
        +snapshot(topic) dict
    }

    AutoAnnotationService --> ModelPool
    AutoAnnotationService --> Predictor
    AutoAnnotationService --> ProvenanceService
    AutoAnnotationService --> TaskRunner
    SamService --> ModelPool
    SamService --> Predictor
    Predictor --> RexOmniAdapter
    Predictor --> SamAdapter
    AutodistillWrapper --> RexOmniAdapter
    AutodistillWrapper --> CaptionOntology
    AutoAnnotationService --> AutodistillWrapper
    RexOmniAdapter --> ModelWeightService
    SamAdapter --> ModelWeightService
    QueueScheduler --> ModelPool
    QueueScheduler --> TrainingRunner
    QueueScheduler --> SseManager
    TrainingRunner --> TrainingService
    PipelineRunner --> AutoAnnotationService
    PipelineRunner --> ExportService
    PipelineRunner --> SnapshotService
    PipelineRunner --> TrainingService
    PipelineRunner --> SseManager
    PipelineService --> PipelineRunner
    QueueScheduler --> TaskRunner
    SseManager --> TrainingService
```

## 4. 程序调用流程（关键链路时序图）

> 完整 .mermaid 源文件同步落盘 `docs/design/sequence-diagram.mermaid`；图中类名与方法名与 §3.6 类图严格一致。
> **M1+M2 实线**：4.1 分片上传、4.2 VLM 自动标注、4.4 审核闭环；**M3 参考（本次不实现，保留供 M3）**：4.3 训练队列、4.5 AutoPipeline。

### 4.1 分片上传与断点续传（F-P0-08）

```mermaid
sequenceDiagram
    autonumber
    participant FE as ChunkUploader.vue
    participant API as api/v1/datasets.py
    participant US as UploadService
    participant CS as ChunkStore
    participant FS as storage/uploads/
    participant DB as PostgreSQL

    FE->>API: POST /datasets/{id}/upload/init<br/>{filename, file_size, chunk_size, md5}
    API->>US: init(dataset_id, req)
    US->>FS: 扫描 uploads/{upload_id}/meta.json
    alt 已存在同 filename+size 会话
        FS-->>US: meta.json（已传分片清单）
        US-->>API: {upload_id, chunk_size, uploaded_parts}
        API-->>FE: 命中续传（跳过已传分片）
    else 新会话
        US->>FS: 创建 uploads/{upload_id}/meta.json + parts/
        US-->>FE: {upload_id, chunk_size, uploaded_parts: []}
    end

    loop 每个分片（并发 ≤4）
        FE->>API: PUT .../parts/{part_no}（二进制 + X-Chunk-MD5）
        API->>US: save_part(upload_id, part_no, bytes, md5)
        US->>CS: write_part()
        CS->>FS: parts/part_{no} 落盘 + MD5 校验
        alt 分片校验失败
            CS-->>US: 抛 3002
            US-->>FE: 该分片标记失败，可重传
        else 成功
            US->>FS: 更新 meta.json（已传清单）
            US-->>FE: 200 {part_no, ok}
        end
    end

    FE->>API: POST .../complete
    API->>US: complete_upload(upload_id)
    US->>CS: merge_parts() → 临时完整文件
    US->>US: 整体 MD5 + 大小 + 扩展名/MIME 白名单校验
    alt 校验失败
        US-->>FE: 3002/3003/3004，保留分片可重传
    else 校验通过
        US->>FS: 原子 rename → datasets/{id}/images/
        US->>DB: 注册 image（宽高/大小/md5/split=none）
        US->>DB: dataset.file_count += n
        US->>FS: 清理 uploads/{upload_id}/
        US-->>FE: {file_path, images: [...]}
    end
```

### 4.2 VLM 自动标注（含 provenance 落库，F-P0-03/F-P0-14）

```mermaid
sequenceDiagram
    autonumber
    participant FE as AutoAnnotateView.vue
    participant API as api/v1/annotation.py
    participant AAS as AutoAnnotationService
    participant POOL as ModelPool
    participant WH as inference/weights.py
    participant ADP as RexOmniAdapter
    participant TR as TaskRunner
    participant AST as AnnotationStore
    participant PVS as ProvenanceService
    participant DB as PostgreSQL
    participant SSE as SseManager

    FE->>API: POST /datasets/{id}/annotate/auto<br/>{engine: rex_omni, ontology, conf, nms_iou, image_ids?}
    API->>AAS: create_task(dataset_id, dto, operator)
    AAS->>DB: 创建后台任务记录（running, total=图片数）
    AAS->>TR: submit(execute, task_id)
    API-->>FE: {task_id}
    FE->>SSE: GET /sse/annotation/{task_id}?token=...
    SSE-->>FE: event: snapshot {status: running, done: 0, total: N}

    TR->>AAS: execute(task_id)
    AAS->>POOL: load("rex_omni-3b", loader)
    POOL->>WH: ensure("rex-omni-3b")
    alt 本地缓存命中
        WH-->>POOL: 路径 + 指纹
    else 未命中
        WH->>WH: ModelScope/hf-mirror 下载 + SHA-256 校验
        WH-->>POOL: 路径 + 指纹
    end
    POOL->>ADP: load(device=cuda:0)
    ADP-->>POOL: 句柄（引用计数=1）

    loop 每批图片（默认 8 张）
        AAS->>ADP: predict(image, ontology)
        ADP-->>AAS: detections（xyxy 绝对坐标 + confidence）
        AAS->>AAS: conf 阈值过滤 + NMS（nms_applied 标记）
        AAS->>AST: 写 annotations/{image_id}/v{n}.json
        AAS->>DB: upsert annotation（geometry_json 归一化, source=vlm_rex,<br/>confidence, provenance_json, noise_state=normal）
        AAS->>PVS: record(vlm, {model_version, imgsz, conf, ontology_version, operator})
        AAS->>DB: image.provenance_json 更新最近一次 VLM 运行<br/>（annotation_status 不变，仍为 unannotated）
        AAS->>SSE: publish(annotation/{task_id}, progress, {done, total})
    end
    SSE-->>FE: event: progress {seq, done, total}
    AAS->>POOL: unload("rex_omni-3b", reason=idle/task_done)
    AAS->>SSE: publish(..., done, {written, skipped})
    SSE-->>FE: event: done
```

### 4.3 训练队列串行执行 + SSE 快照协议（F-P0-09）——【M3 参考 · 本次不实现】

```mermaid
sequenceDiagram
    autonumber
    participant FE as TrainingView.vue
    participant API as api/v1/training.py
    participant TS as TrainingService
    participant QS as QueueScheduler
    participant POOL as ModelPool
    participant RUN as TrainingRunner
    participant DB as PostgreSQL
    participant SSE as SseManager

    FE->>API: POST /projects/{pid}/training/tasks<br/>{dataset_id, snapshot_id, yolov8n, epochs, batch:8, imgsz:640, device:cuda:0, seed, noise_aware}
    API->>TS: create(project_id, dto)
    TS->>DB: insert training_task(status=queued) + training_queue(position=N)
    TS-->>FE: {task_id, status: queued, queue_position: N}
    FE->>SSE: GET /sse/training/{task_id}?token=...
    SSE-->>FE: event: snapshot {status: queued, position: N, queue: [...]}

    QS->>QS: 单消费者轮询：取 position 最小的 waiting 任务
    QS->>DB: training_queue.status=running；training_task.status=running, started_at=now
    QS->>POOL: acquire_exclusive("training")
    POOL->>POOL: 卸载全部推理模型 + torch.cuda.empty_cache() + 上锁
    POOL->>SSE: publish(models, state_change, {exclusive: training})
    QS->>RUN: run(task_id)（独立子进程：Ultralytics）
    loop 每 epoch
        RUN->>RUN: 解析 results.csv → progress{current_epoch, loss}
        RUN->>DB: training_task.progress 更新
        RUN->>SSE: publish(training/{id}, progress, {epoch, loss})
        SSE-->>FE: event: progress
    end

    alt 用户取消
        FE->>API: POST /training/tasks/{id}/cancel
        API->>QS: cancel(task_id)
        QS->>RUN: kill(pid)（终止子进程 + dataloader workers）
        QS->>DB: status=cancelled, finished_at=now
        QS->>POOL: release_exclusive()
        QS->>SSE: publish(..., state_change, {status: cancelled}) + done
    else 子进程崩溃 / 服务重启
        QS->>QS: recover_on_boot()：扫描 running → 置 recovering
        QS->>DB: status=recovering（SSE 推 state_change）
        QS->>RUN: 重试一次 or 标记 failed（按策略配置）
    else 正常完成
        RUN-->>QS: best.pt + results.csv
        QS->>DB: status=succeeded, metrics_json{mAP50,mAP50_95,P,R,F1}, finished_at
        QS->>DB: insert model_version(pt, weight_path)
        QS->>POOL: release_exclusive()
        QS->>SSE: publish(..., state_change, {status: succeeded}) + done
        SSE-->>FE: event: done（队列推进下一位）
    end
```

### 4.4 审核闭环与 diff 留痕（F-P0-11）

```mermaid
sequenceDiagram
    autonumber
    participant AN as 标注员 FE
    participant API as api/v1/annotation.py
    participant AS as AnnotationService
    participant RS as ReviewService
    participant AST as AnnotationStore
    participant DB as PostgreSQL
    participant SSE as SseManager
    participant RV as 审核员 FE

    AN->>API: PUT /images/{id}/annotations {shapes}
    API->>AS: save(image_id, dto, operator)
    AS->>AST: 读当前 v{n} → 计算 diff → 写 v{n+1}.json
    AS->>DB: annotation 行同步增删改；image.annotation_version=n+1
    AS->>DB: insert annotation_history(action=modify, diff_json)
    AS-->>AN: {version: n+1, saved_at}
    AN->>API: POST /images/{id}/submit
    API->>RS: submit(image_id, operator)
    RS->>DB: image.annotation_status=pending_review
    RS->>DB: insert annotation_history(action=submit, diff_json=与上版对比)
    RS->>SSE: publish(quality/{pid}, state_change, {pending_count})
    RS-->>AN: 已提交

    RV->>API: GET /projects/{pid}/review/queue
    API->>RS: queue(project_id)
    RS-->>RV: 待审图片列表
    RV->>API: GET /images/{id}/diff?from_v=n-1&to_v=n
    API->>AS: diff(image_id, from_v, to_v)
    AS-->>RV: {added[], removed[], modified[]}（三色框渲染）
    alt 驳回
        RV->>API: POST /images/{id}/review {action: reject, reject_reason}
        API->>RS: review(image_id, dto, operator)
        RS->>DB: annotation_status=rejected
        RS->>DB: insert annotation_history(action=review_reject, reject_reason)
    else 通过
        RV->>API: POST /images/{id}/review {action: pass}
        API->>RS: review(image_id, dto, operator)
        RS->>DB: annotation_status=approved
        RS->>DB: insert annotation_history(action=review_pass)
    end
    RS->>SSE: publish(quality/{pid}, state_change, {image_id, status})
```

### 4.5 AutoPipeline 三阶段编排（F-P0-16）——【M3 参考 · 本次不实现】

```mermaid
sequenceDiagram
    autonumber
    participant FE as PipelineView.vue
    participant API as api/v1/pipeline.py
    participant PS as PipelineService
    participant PR as PipelineRunner
    participant AAS as AutoAnnotationService
    participant ES as ExportService
    participant SS as SnapshotService
    participant TS as TrainingService
    participant DB as PostgreSQL
    participant SSE as SseManager

    FE->>API: POST /pipelines/{id}/run
    API->>PS: run(pipeline_id)
    PS->>DB: 校验 status=draft → status=running, stage=annotating
    PS->>PR: execute(pipeline_id)
    API-->>FE: {status: running, stage: annotating}
    FE->>SSE: GET /sse/pipeline/{id}?token=...
    SSE-->>FE: event: snapshot {stage: annotating, config 摘要}

    rect rgb(20, 24, 32)
    Note over PR,DB: 阶段 1 自动标注（source=vlm_*，audit 标记）
    PR->>AAS: 复用 4.2 链路（ontology + conf_threshold）
    AAS-->>PR: 写入完成（annotation_status=auto_generated）
    PR->>DB: pipeline.stage=dataset_building
    PR->>SSE: publish(pipeline/{id}, state_change, {stage: dataset_building})
    end

    rect rgb(20, 24, 32)
    Note over PR,DB: 阶段 2 数据集生成 + 快照
    PR->>ES: 从 input_dataset 生成 output_dataset（YOLO 格式, split 8:1:1）
    ES->>DB: insert dataset(kind=image, source_path) + images 复制索引
    PR->>SS: create(output_dataset_id, operator=pipeline)
    SS->>SS: 文件级 SHA-256 + 整体指纹 + manifest 落盘
    SS->>DB: insert dataset_snapshot(fingerprint)
    PR->>DB: pipeline.output_dataset_id, stage=training_queued
    PR->>SSE: publish(..., state_change, {stage: training_queued, snapshot})
    end

    rect rgb(20, 24, 32)
    Note over PR,DB: 阶段 3 训练入队（复用 4.3 链路）
    PR->>TS: create(project, {dataset: output, snapshot_id, model_family, variant, epochs, batch, imgsz, device, noise_aware: true})
    TS->>DB: insert training_task(queued) + training_queue
    PR->>DB: pipeline.training_task_id, stage=done, status=succeeded
    PR->>SSE: publish(..., state_change, {stage: done}) + done
    SSE-->>FE: event: done（产物卡片：数据集/快照/训练任务）
    end

    alt 任一阶段失败
        PR->>DB: status=failed, stage=error, error_message
        PR->>SSE: publish(..., error, {stage, message})
        Note right of PR: 已产出保留可查；cancel 同理回收显存/杀子进程
    end
```

---

## 5. 待明确事项（需主理人/用户确认或后续 spike）

> **已裁决事项（用户裁决 2026-10-18，主理人转达）**：U1、U4、U6、U7、U9、U10 已结案，结论并入正文；开放项仅 U2/U3/U5/U8。

| # | 事项 | 状态 | 结论 / 处理 |
|---|---|---|---|
| U1 | AutoPipeline（F-P0-16）与训练队列（F-P0-09）的落地里程碑 | **已裁决** | **整体后移 M3**：训练串行队列 + SSE 训练进度 + 子进程执行 + AutoPipeline 三阶段 + EvaluationView/CockpitView + CLI `pipeline run` 均不在 M1+M2；规格 §14.1 的 M1 验收口径相应调整为 M3 验收（偏离记录见 §0） |
| U2 | Rex-Omni-3B 的具体推理接口（transformers 版本、processor、prompt 模板、ModelScope 仓库 ID）规格未定义 | **开放** | T04 首个 spike 项：跑通官方仓库最小推理，冻结版本与 prompt 模板写入 `ontology.py` 注释 |
| U3 | SAM2.1 权重（sam2.1 hiera large ≈900MB）国内镜像可用性 | **开放** | 优先 ModelScope；失败回退 GitHub releases + hf-mirror；均在 `manifest.json` 登记 |
| U4 | 金标准"最小闭环"边界（F-P0-13 回归验证执行时机） | **已裁决** | M1+M2 交付**金标准集管理（setup/双盲/仲裁/冻结）+ 回归验证入口预留**；回归执行（金标准 AP + McNemar）随 M3 模型来源就绪后落地。F-P0-13 要求三件套随 v1.0（=M1-M4）交付，M3 落地不违反该口径 |
| U5 | 原型 GPU 卡示例为 "RTX 4090 12GB"，实际开发机为 RTX 4060 Laptop 8GB | **开放** | 原型仅示意；默认 yolov8n + batch 8 + imgsz 640 + FP16；设置页展示真实显存 |
| U6 | 训练取消时 Windows 下 Ultralytics DataLoader worker 进程清理 | **已裁决** | 随训练队列一并后移 M3；M3 方案：子进程以进程组启动，取消时杀进程组，需实测验证 |
| U7 | MJPEG 视频文件流（§11.9）是否纳入 M1+M2 | **已确认** | 不纳入，仅 `[P1占位]` 路由（与团队口径一致） |
| U8 | autodistill 包与 torch/ultralytics 版本共存（其依赖 supervision 等） | **开放** | T04 spike 验证；失败则切"最小自实现"兜底（§1.4），不影响任务边界 |
| U9 | 前端 i18n（中/EN）在 M1+M2 的实现深度 | **已裁决** | **中英双语随首版同步交付**：T01 建 vue-i18n 框架 + 语言包骨架 + 切换 store；T03/T04 全部视图文案走 i18n key；英文按原型 +30% 长度预留（约定见 §8.7） |
| U10 | `training_task.experiment_run_id` 等 P1 关联列的建立时机 | **已明确** | 随 M3 revision 0002 与 experiment_run 表一并添加（§3.1 注） |

## Part B · 任务分解

## 6. 依赖包清单

### 6.0 后端 Python 运行环境（uv · 用户指定 2026-10-18）

**结论：后端 Python 运行环境唯一管理工具为 [uv](https://docs.astral.sh/uv/)（本机实测 uv 0.7.12）。** 虚拟环境只由 `uv venv` 创建/接管，包安装只走 `uv pip install`（与 pip CLI 兼容），**禁止混用 `pip install` / `python -m pip`**，避免双轨漂移；前端仍为 npm（`.npmrc` npmmirror）。

| 项 | 约定 |
|---|---|
| 解释器 | CPython 3.13（`requires-python = ">=3.13"`）；`uv venv --python 3.13` 由 uv 解析，本机实测 3.13.14；也可传受管绝对路径 `--python C:/Users/xinmi/.workbuddy/binaries/python/versions/3.13.12/python.exe` |
| venv 位置 | 隔离铁律：位于受管运行时目录下（本机 `C:/Users/xinmi/.workbuddy/binaries/python/envs/markflow`，Windows 布局 `Scripts/`），禁止全局安装 |
| 接管旧 venv | `uv venv <path> --python <解释器>` 对已存在的标准 venv 幂等接管（v1.2 已实操：T01 的 venv 被 uv 接管后 imports + alembic 连库复验通过） |
| 安装命令 | `uv pip install --python <venv>/Scripts/python.exe <pkgs>`（Windows）；Linux/macOS 为 `<venv>/bin/python` |
| 镜像源 | 集中在 `backend/pyproject.toml` 的 `[tool.uv] index-url = "https://mirrors.aliyun.com/pypi/simple/"`（已验证：不带 `--index-url` 即走阿里源）；临时覆盖用环境变量 `UV_INDEX_URL` |
| 运行方式 | venv 为标准布局，激活（`Scripts/activate`）后 uvicorn/alembic/pytest 用法与 `python -m venv` 创建的 venv 完全一致 |
| requirements 角色 | `requirements.txt` 仍为全量声明（供审计与 CI）；日常安装按任务分批（见 §6.1 末「安装顺序约束」） |

### 6.1 backend（requirements.txt，M1+M2 裁剪）

```
# --- Web 框架与服务 ---
fastapi>=0.115,<1.0              # REST + SSE 框架
uvicorn[standard]>=0.30,<1.0     # ASGI 服务器（单进程部署约束）
python-multipart>=0.0.9          # 表单/文件上传
aiofiles>=24.1                   # 异步文件 IO（下载/大文件）

# --- 数据层 ---
SQLAlchemy>=2.0.30,<3.0          # ORM（Mapped 类型注解 + 2.0 风格）
alembic>=1.13,<2.0               # 迁移（autogenerate + 版本链）
psycopg[binary]>=3.2,<4.0        # PostgreSQL 驱动

# --- 配置与校验 ---
pydantic>=2.7,<3.0               # DTO
pydantic-settings>=2.3,<3.0      # 环境变量配置

# --- 安全 ---
pyjwt>=2.8,<3.0                  # JWT 签发/校验
bcrypt>=4.1,<5.0                 # 密码哈希（直接调用，免 passlib 版本噪音）

# --- 工具 ---
httpx>=0.27                      # 权重下载（镜像源）+ 测试客户端
loguru>=0.7                      # 结构化日志（可选；否则用 core/logging.py 标准库）

# --- 图像与几何 ---
pillow>=10.4                     # 图片解码/宽高/缩略图
numpy>=1.26,<2.0                 # 数值基础
opencv-python-headless>=4.10     # 图像处理/几何（headless 免 GUI 依赖）
pycocotools>=2.0.7               # COCO 导入导出/评估（最小闭环 AP）
lxml>=5.2                        # Pascal VOC XML

# --- 模型推理（GPU 紧缩模式；训练依赖见下方 M3 块）---
torch>=2.4,<2.6                  # CUDA 12.1 轮次；8GB 显存紧缩策略见 §1.5
transformers>=4.44,<5.0          # Rex-Omni-3B VLM 推理
accelerate>=0.33                 # 模型加载/设备管理
sam2>=1.1                        # SAM2.1 官方包（或按适配层要求固定 commit）
autodistill>=0.6.0               # 引擎集成（CaptionOntology + BaseModel 接口；冲突则走 §1.4 兜底）

# --- M3 追加依赖（训练队列/AutoPipeline 落地时安装，本次不装）---
ultralytics>=8.3,<9.0            # YOLO v8/v11/v26 训练与推理（与 torch 版本联动）

# --- 开发（requirements-dev.txt）---
pytest>=8.3
pytest-asyncio>=0.24
ruff>=0.6
```

**安装顺序约束（国内镜像，命令统一走 uv）**：先装 CPU 无关包 → 再按 PyTorch 官方/国内 wheel 源装 torch → 最后装 ultralytics/transformers/sam2，避免解析器反复重算 torch。
- uv 镜像：`backend/pyproject.toml` 的 `[tool.uv] index-url`（阿里源；临时覆盖 `UV_INDEX_URL`）；
- torch 国内 wheel 源（二选一）：`uv pip install --python <venv> --index-url https://download.pytorch.org/whl/cu124 torch`（官方，慢）或上海交大镜像 `https://mirror.sjtu.edu.cn/pytorch-wheels/cu124`；
- sam2 官方包来自 GitHub：`uv pip install --python <venv> git+https://github.com/facebookresearch/sam2`（权重走 ModelScope，代码走 GitHub，见 §1.6）。

### 6.2 frontend（package.json 要点）

```jsonc
{
  "name": "markflow-frontend",
  "scripts": {
    "dev": "vite",
    "build": "vue-tsc --noEmit && vite build",
    "preview": "vite preview",
    "test": "vitest run"
  },
  "dependencies": {
    "vue": "^3.5.13",                       // 框架
    "vue-router": "^4.4.5",                 // 路由（项目上下文路由）
    "pinia": "^2.2.6",                      // 状态管理
    "ant-design-vue": "^4.2.6",             // 组件库（主题定制，§1.3.1）
    "@ant-design/icons-vue": "^7.0.1",      // 图标（与原型 SVG sprite 并用）
    "vue-i18n": "^9.14.1",                  // 中英双语（T01 接线，§8.7 约定）
    "axios": "^1.7.7"                       // HTTP 客户端
  },
  "devDependencies": {
    "typescript": "~5.6.2",
    "vite": "^5.4.10",
    "@vitejs/plugin-vue": "^5.1.4",
    "vue-tsc": "^2.1.6",
    "vitest": "^2.1.4",
    "@vue/test-utils": "^2.4.6"
  }
}
```

- **不含 `@antv/*` / echarts**（图表自绘 SVG，§1.3.4）；不含 Tailwind（样式层 = tokens.css + components.css，与原型同构）。
- npm 镜像：`npm config set registry https://registry.npmmirror.com`（或项目级 `.npmrc`）。

### 6.3 国内镜像源配置汇总

| 层 | 配置 | 落点 |
|---|---|---|
| Python 包（uv） | `index-url=https://mirrors.aliyun.com/pypi/simple/` | `backend/pyproject.toml` 的 `[tool.uv]`（临时覆盖：`UV_INDEX_URL`） |
| torch | cu124 wheel 源（官方/交大镜像二选一） | README 安装命令（`uv pip install --index-url ...`） |
| npm | `registry=https://registry.npmmirror.com` | `frontend/.npmrc` |
| 模型权重 | `WEIGHT_SOURCE=auto` / `HF_ENDPOINT=https://hf-mirror.com` / `MODELSCOPE_CACHE` | `backend/.env.example` + `deploy/scripts/fetch-weights.sh` |

---

## 7. 任务列表（按实现顺序 · 工程师施工顺序）

> **本次（M1+M2）施工范围 = T01~T04**（用户裁决 2026-10-18）；T05 已整体后移 M3，见本文末 T05 节。各任务 blockedBy 仅标注本次范围内的依赖。

### T01 · 项目基础设施与双端骨架（M1）

- **Source Files**：
  - 根：`README.md`、`.gitignore`、`.env.example`
  - backend：`pyproject.toml`、`requirements.txt`、`requirements-dev.txt`、`.env.example`、`app/main.py`（仅 health + 路由挂载点）、`app/core/config.py`、`app/core/logging.py`、`migrations/alembic.ini`、`migrations/env.py`、`migrations/script.py.mako`
  - frontend：`package.json`（含 `vue-i18n`）、`.npmrc`、`vite.config.ts`、`tsconfig.json`、`tsconfig.node.json`、`index.html`、`.env.example`、`src/main.ts`、`src/App.vue`、`src/styles/tokens.css`、`src/styles/antd-theme.ts`、`src/styles/global.css`、**`src/i18n/index.ts`、`src/locales/zh-CN.ts`、`src/locales/en-US.ts`、`src/stores/ui.ts`（主题 + 语言 + 侧栏状态）**
  - deploy：`docker/compose.yml`（PostgreSQL 15+ 卷持久化 + 健康检查）、`scripts/init-storage.sh`
- **Dependencies**：无
- **Priority**：P0
- **工作量**：M
- **验收点**：① `docker compose up -d` 起 PostgreSQL，`psql` 可连；② `alembic current` 可连库（versions 空）；③ `uvicorn app.main:app` 起服务，`/health` 200；④ `npm run dev` 起前端，登录页 + AppShell 壳层导航可见，**暗色基准与亮色切换均符合原型 tokens.css**（AntD 组件主题已按 §1.3.1 映射生效）；⑤ **中英切换即时生效、与原型顶栏切换行为一致（localStorage 持久化 + AntD locale 联动）**；⑥ 目录结构与 §2 一致。

### T02 · 后端数据层 + 认证授权 + 项目/数据集 CRUD（M1）

- **Source Files**：
  - `app/models/`（`base.py`、`user.py`、`project.py`、`dataset.py`、`annotation.py`、`snapshot.py`、`golden.py`、`__init__.py`；**training.py / pipeline.py 不建，随 M3 revision 0002**）
  - `migrations/versions/0001_baseline.py`（**14 张表**）、`scripts/init_db.py`
  - `app/schemas/`（`common.py`、`auth.py`、`user.py`、`project.py`、`dataset.py`、`category.py`）
  - `app/services/`（`auth_service.py`、`user_service.py`、`project_service.py`、`dataset_service.py`、`category_service.py`）
  - `app/api/v1/`（`router.py`、`auth.py`、`projects.py`、`datasets.py`、`categories.py`）
  - `app/core/`（`security.py`、`deps.py`、`errors.py`）、`app/utils/ids.py`、`app/utils/hashing.py`
  - `tests/`（`conftest.py`、`test_auth.py`、`test_projects.py`、`test_contract.py`）
- **Dependencies**：T01
- **Priority**：P0
- **工作量**：L
- **验收点**：① 空库 `alembic upgrade head` 建成 §3.1 的 14 张 M1+M2 表；② 登录/刷新/登出/me 全通过，bcrypt + JWT 双令牌；③ 项目 CRUD + 成员管理 + **task_type 创建后不可改**（接口层拒绝）；④ 数据集/类别 CRUD + 项目隔离校验（非成员 403）；⑤ 角色守卫（ADMIN/TRAINER/REVIEWER/QUALITY_ENGINEER）单测覆盖；⑥ pytest 全绿。

### T03 · 分片上传/文件管理/导入导出 + 前端主链路（M1）

- **Source Files**：
  - backend：`app/storage/`（`layout.py`、`chunk_store.py`、`annotation_store.py`）、`app/services/`（`upload_service.py`、`file_service.py`、`import_service.py`、`export_service.py`、`snapshot_service.py`）、`app/utils/geo.py`、`app/api/v1/datasets.py`（上传/导入/导出/快照/stats 端点）、`app/api/v1/files.py`、`app/schemas/dataset.py`（上传/导入/导出/快照 DTO）、`app/cli.py`（先落 `db init`/`weights fetch` 骨架）
  - frontend：`src/api/`（`client.ts`、`auth.ts`、`projects.ts`、`datasets.ts`、`files.ts`、`types.ts`）、`src/stores/`（`auth.ts`、`project.ts`、`dataset.ts`；`ui.ts` 已在 T01 建）、`src/router/index.ts`、`src/components/layout/`（`AppShell.vue`、`PageHeader.vue`、`ProjectSwitcher.vue`）、`src/components/uploader/`（4 个组件）、`src/components/common/`（`MetricCard.vue`、`DataTable.vue`、`EmptyState.vue`）、`src/components/provenance/`（`FingerprintChip.vue`）、`src/views/`（`LoginView.vue`、`ProjectListView.vue`、`ProjectNewView.vue`、`DatasetView.vue`、`UploadView.vue`、`FilesView.vue`）、`src/utils/format.ts`、`src/locales/`（zh-CN/en-US 填充本任务视图文案）
- **Dependencies**：T01、T02
- **Priority**：P0
- **工作量**：L
- **验收点**：① 10GB 分片上传：init 幂等续传、分片 MD5 校验、complete 合并 + 整体校验 + 原子入库；② 白名单/配额/路径穿越防护（规格 §13.1）；③ YOLO/YOLO-Seg/COCO/VOC/LabelMe 导入 + 类别冲突映射；④ 多格式导出 ZIP + train/val/test 比例 + 降级警告 + **导出触发快照指纹**；⑤ 文件浏览/下载不越权；⑥ 前端"登录→项目→数据集→上传→导入→导出"全链路可跑，视觉符合原型对应屏幕；⑦ **全部视图文案走 i18n key（禁止硬编码），中英文两版渲染无溢出、无截断（关键屏截图核对，英文按 +30% 长度预留）**。

### T04 · 智能标注闭环：VLM/SAM/Canvas/审核/血缘/金标准（M2）

- **Source Files**：
  - backend：`app/pipeline/`（`ontology.py`、`autodistill_wrapper.py`、`rex_omni_adapter.py`、`sam_adapter.py`、`locate_anything_adapter.py`[P1占位]）、`app/inference/`（`model_pool.py`、`predictor.py`、`weights.py`）、`app/services/`（`model_weight_service.py`、`auto_annotation_service.py`、`sam_service.py`、`annotation_service.py`、`review_service.py`、`provenance_service.py`、`golden_service.py`）、`app/workers/task_runner.py`、`app/api/v1/annotation.py`、`app/api/v1/quality.py`、`app/schemas/annotation.py`、`app/schemas/golden.py`、`deploy/scripts/fetch-weights.sh`
  - frontend：`src/components/canvas/`（7 个组件）、`src/components/provenance/`（`ProvLegend.vue`、`ConfidenceLegend.vue`、`LineageChain.vue`）、`src/components/status/`（`StatusBadge.vue`、`GateBadge.vue`、`GateBanner.vue`）、`src/components/charts/`（首批：`Sparkline.vue`、`Histogram.vue`、`MiniBars.vue`）、`src/components/sse/`（`useSse.ts`、`SseStatusPill.vue`、`SseReconnectBanner.vue`）、`src/api/annotation.ts`、`src/api/quality.ts`、`src/api/sse.ts`、`src/api/categories.ts`、`src/stores/annotation.ts`、`src/views/`（`AutoAnnotateView.vue`、`AnnotationView.vue`、`ReviewView.vue`、`GoldenSetView.vue`）、`src/utils/coords.ts`、`src/utils/shortcuts.ts`
- **Dependencies**：T01、T02、T03
- **Priority**：P0
- **工作量**：L
- **验收点**：① Rex-Omni 批量自动标注：GPU 加载 → xyxy 透传 → 置信度阈值/NMS → 落库（confidence/source/provenance 100% 完整，F-P0-14）；② SAM2.1 Mask 精修 + 画布 BBox/Mask 独立开关；③ Canvas：矩形/多边形/编辑/删除/NMS/单框隐藏/快捷键/自动保存/缩放抓手，500 实例 60fps；④ 提交→审核→驳回(必填原因)/通过 + 前后版本 diff 留痕；⑤ 血缘查询（按图/来源/操作者聚合）；⑥ 金标准最小闭环：setup/双盲/仲裁/freeze + **回归验证入口预留**（回归执行随 M3 模型来源就绪后落地，U4 已裁决；F-P0-13 三件套按 v1.0（=M1-M4）口径交付，M3 落地不违反规格）；⑦ 权重国内镜像下载 + SHA-256 校验；⑧ SSE 快照协议在自动标注链路生效；⑨ **端到端验收止于「上传→导入→自动标注→人工修正→审核→导出」；本任务全部视图文案走 i18n key，中英文两版渲染无溢出、无截断（关键屏截图核对）**。

### T05 · 训练串行队列 + AutoPipeline + 端到端集成 ——【M3 任务 · 不在本次范围 · 保留供 M3 参考】

> **用户裁决 2026-10-18**：本任务整体后移 M3（规格偏离记录见 §0）。以下文件清单与验收点原文保留，供 M3 规划参考；M3 开工前应由架构师按届时基线复核。连锁事项：Alembic revision `0002`（training_task/training_queue/model_version/pipeline 四表 + P1 关联列）、`/sse/training`、`/sse/models`、`/sse/pipeline` 端点、ultralytics 依赖、GPU 紧缩模式训练侧接线（`acquire_exclusive` 在 M1+M2 已实现并单测）。

- **Source Files**：
  - backend：`app/workers/`（`queue.py`、`training_runner.py`、`pipeline_runner.py`）、`app/services/`（`training_service.py`、`pipeline_service.py`）、`app/streaming/`（`sse_manager.py`、`events.py`）、`app/api/v1/`（`training.py`、`pipeline.py`、`sse.py` 补齐 training/models/pipeline 端点、`mjpeg.py`[P1占位]）、`app/schemas/`（`training.py`、`pipeline.py`、`sse.py`）、`migrations/versions/0002_m3_training_pipeline.py`
  - frontend：`src/components/status/`（`TrainTrackCard.vue`、`QueueRail.vue`）、`src/components/charts/`（`LossChart.vue`、`PrCurve.vue`）、`src/api/`（`training.ts`、`pipeline.ts`）、`src/stores/`（`training.ts`、`pipeline.ts`）、`src/views/`（`TrainingView.vue`、`PipelineView.vue`、`CockpitView.vue`、`EvaluationView.vue`[基础版]）
  - `app/cli.py` 补齐 `pipeline run`（F-P0-16 CLI 入口）
- **Dependencies**：T01、T02、T03、T04（M1+M2 全部完成）
- **Priority**：P0（M3）
- **工作量**：L
- **验收点**：① 训练队列串行（单 running）+ 位次 + 取消（杀进程组）+ 崩溃恢复（recovering）；② SSE 快照协议：连接即快照、seq 增量、断线重拉；③ **GPU 紧缩模式**：训练前卸载推理模型（`/sse/models` 可见状态变化）；④ AutoPipeline 三阶段一键执行（WebUI + CLI 等价），产物三元组（数据集/快照/训练任务）可追溯，`source=vlm_*` + `auto_generated` 审核态 + noise_aware 默认开启；⑤ 端到端验收：上传→导入→自动标注→人工修正→审核→导出→流水线→训练→指标卡；⑥ 评估基础指标（mAP50/mAP50-95/P/R/F1）来自 results.csv 解析。

---

## 8. 共享知识（跨文件约定 · 全站唯一语义）

### 8.1 命名规范

| 层 | 规范 |
|---|---|
| 后端 Python | 包/模块 snake_case；类 PascalCase；函数/变量 snake_case；常量 UPPER_SNAKE |
| 前端 Vue | 组件文件 PascalCase（`AnnotationCanvas.vue`）；组合式 `useXxx.ts`；store `xxx.ts`；API 模块按资源名单；CSS 类名沿用原型 BEM 风格（`.annot-row__name`） |
| 数据库 | 表名/列名 snake_case；表名单数（`user`/`project`/`image`）；索引 `idx_{表}_{列}`；外键 `fk_{表}_{引用}`；唯一键 `uk_{表}_{列}` |
| API | REST 名词复数 + kebab；路径带 `project_id` 上下文；版本前缀 `/api/v1` |
| TS 类型 | 接口名 = 后端 DTO 名；字段 camelCase（拦截器自动转换） |

### 8.2 状态机定义（四组 + 审核态 + 数据集态 + 流水线阶段，全站唯一语义，禁止复用为其他含义）

| 组 | 状态值 | 颜色/形状编码（原型） | 归属字段 |
|---|---|---|---|
| ① 任务运行态 | `queued`（空心圆）/ `running`（半环自转）/ `succeeded`（对勾实心）/ `failed`（叉实心）/ `cancelled`（斜杠）/ `recovering`（弧+虚线描边） | neutral/info/success/danger/muted/warning | `training_task.status`、`training_queue.status`、`pipeline.status` |
| ② 金标准生命周期 | `draft`（虚线空心）/ `arbitrated`（实心双勾）/ `frozen`（实心+锁） | neutral/info/primary | `golden_set_sample.status` |
| ③ 门禁 | `pass` / `fail`（大徽标：h32 pill、2px 描边、12px/600 大写 .08em，**永远带文字**） | success/danger | 回归报告 `conclusion`、六项门槛 |
| ④ 噪声态 | `noise_suspect`（三角+问号）/ `noise_filtered`（划掉）/ `downweighted`（下箭头+50% 点）；`normal` 为默认无徽标 | warning/gray/neutral | `annotation.noise_state` |
| ⑤ 审核态 | `unannotated` / `pending_review` / `approved` / `rejected` / `auto_generated`（AutoPipeline 专用，跳过人工流转） | — | `image.annotation_status` |
| ⑥ 数据集态 | 1=构建中 / 2=就绪 / 3=异常（SMALLINT） | — | `dataset.status` |
| ⑦ 流水线阶段 | `idle` / `annotating` / `dataset_building` / `training_queued` / `done` / `error` | — | `pipeline.stage` |

**关键流转规则**：自动标注（人工闭环路径）写入**不改变** `image.annotation_status`（仍 `unannotated`），仅在 `image.provenance_json` 记录最近一次 VLM 运行；AutoPipeline 写入才置 `auto_generated`；`frozen` 后仅允许增补不允许修改/删除；`auto_generated` 与人工审核态互斥。

### 8.3 错误码规范

响应统一 `{code, data, message}`，`code=0` 成功；业务错误 4 位数字，模块分段：

| 段 | 模块 | 示例 |
|---|---|---|
| 1000 | 认证授权 | 1001 凭证错误 / 1002 令牌过期 / 1003 无权限 / 1004 非项目成员 |
| 2000 | 项目 | 2001 不存在 / 2002 任务类型已锁定不可改 / 2003 成员已存在 |
| 3000 | 数据集/上传 | 3001 上传会话不存在或过期 / 3002 分片或整体校验失败 / 3003 超出磁盘配额 / 3004 文件类型不在白名单 / 3005 路径穿越拦截 |
| 4000 | 标注审核 | 4001 标注不存在 / 4002 审核状态冲突（如重复提交）/ 4003 类别与任务类型不匹配 / 4004 驳回原因必填 |
| 5000 | 训练 | 5001 任务不可取消（已终态）/ 5002 设备不可用 / 5003 显存协调中（推理被训练独占）/ 5004 训练进程异常退出 |
| 6000 | 流水线 | 6001 阶段执行失败 / 6002 配置已锁定（运行中不可编辑）/ 6003 依赖未就绪 |
| 7000 | 推理/权重 | 7001 权重下载失败 / 7002 指纹校验失败 / 7003 模型加载 OOM |
| 9000 | 系统 | 9001 内部错误 / 9002 数据库错误 / 9003 存储不可写 |

HTTP 映射：400（参数/校验）/ 401（认证）/ 403（权限/隔离）/ 404 / 409（状态冲突）/ 413（超配额/超大）/ 500 / 503（显存协调中）。

### 8.4 SSE 事件协议

- 信封：`{"seq": int, "type": "snapshot|progress|state_change|done|error", "ts": ISO8601, "payload": {...}}`；`seq` 每主题单调递增；连接建立**先发 snapshot**；15s 心跳 `event: ping`；客户端断线 → 指数退避重连（1s→2s→4s→上限 30s）→ 重连先拉 snapshot → 检测 seq 断档立即重拉。
- 主题与 payload 要点：`annotation/{task_id}`（progress: done/total；done: written/skipped）为 M1+M2 实线；`training/{task_id}`（progress: epoch/loss；state_change: status；done: metrics）、`models`（state_change: loaded/unloaded/exclusive）、`pipeline/{id}`（state_change: stage）随 M3 交付。
- 前端 `useSse.ts` 统一处理；store 合并规则：snapshot 全量替换、progress 字段合并、state_change 触发列表刷新。

### 8.5 前端 API 客户端分层

`api/client.ts`（axios 实例：baseURL 来自 `VITE_API_BASE`、请求注入 Bearer、snake↔camel 转换、错误码 → message 提示）→ `api/*.ts`（按资源的语义化函数，返回 `data` 已解包）→ store（状态）→ 视图。**视图禁止直接 import client 发请求**；SSE 走独立 `api/sse.ts`（不经过 axios）。

### 8.6 Canvas 坐标约定

| 场景 | 坐标系 |
|---|---|
| 模型推理（Rex-Omni/autodistill） | 绝对像素 **xyxy** `[x0,y0,x1,y1]`（规格术语表，直接透传） |
| Canvas 交互（屏幕→图像） | 屏幕坐标 → 图像绝对坐标（缩放/平移变换，`utils/coords.ts`） |
| 入库 `annotation.geometry_json` | **归一化**：box = `[xc,yc,w,h]`（0-1）；polygon = 顶点数组（0-1）（规格 §10.4） |
| 导出 | 按目标格式转换：YOLO 归一化 xywh；VOC 绝对 xyxy；COCO 绝对 xyxy + RLE（多边形栅格化） |
| 降级规则 | polygon→box 用外接矩形 + **显式警告**（F-P0-01/F-P1-08）；box→polygon 生成四角单点多边形并标注降级 |

---

### 8.7 i18n 约定（中英双语同步交付，用户裁决 2026-10-18）

| 项 | 约定 |
|---|---|
| 框架 | vue-i18n（Composition API 模式）；`src/locales/zh-CN.ts` 为源语言包，`en-US.ts` 为镜像；T01 建骨架，T03/T04 按视图填充；fallback = zh-CN |
| key 命名 | 语义化点分层级：`页面.模块.元素`（如 `dataset.export.modal.title`、 `annotate.toolbar.nms`）；禁止用中文或英文原文直接做 key；通用词入 `common.*` |
| 切换与持久化 | 顶栏分段控件（中/EN，与原型一致）→ `stores/ui.ts` 写入 localStorage → `i18n.global.locale`；AntD `<a-config-provider :locale>` 与 dayjs locale 联动切换 |
| 指标名不译 | 技术指标与专有名词**永不翻译**：mAP50-95 / Kappa / ECE / TIDE / McNemar / Bootstrap / ontology / provenance / fingerprint / NMS / IoU / SSE / MJPEG / golden set 等保持原样（原型 02-design-system 关键决策 5） |
| 格式化 | 日期/时间经 i18n 封装的格式化函数（内部 dayjs，UTC 存储、本地展示）；数字千分位 + 小数位按语境固定；**数值列一律 `.num` 等宽右对齐**，避免中英切换抖动 |
| 长度预留 | 英文文案按原型 +30% 长度预留（导航项、按钮、表头不换行，溢出 ellipsis + tooltip）；T03/T04 验收含中英文截图核对 |
| 禁止项 | 视图/组件内禁止硬编码面向用户的文案（错误提示、空态、按钮、tooltip 全部走 key）；仅开发期 console 日志可用中文 |

### 8.8 状态机与批次对照（M1+M2 实线 vs M3）

| 状态组 | M1+M2 实线 | M3 |
|---|---|---|
| ⑤ 审核态（image.annotation_status） | ✅ 实线（T04） | — |
| ④ 噪声态（annotation.noise_state） | ✅ 字段与 `normal` 默认实线；suspect/filtered/downweighted 徽标渲染实线（状态变更驱动在 M5 Cleanlab） | — |
| ② 金标准生命周期 | ✅ 实线（T04） | — |
| ⑦ 流水线阶段 | — | M3（pipeline.stage） |
| ① 任务运行态（queued/running/succeeded/failed/cancelled/recovering） | 语义与徽标组件实线（T04 StatusBadge 覆盖全组） | M3（training_task/training_queue 驱动） |
| ⑥ 数据集态 | ✅ 实线（T02/T03） | — |

---

## 9. 任务依赖图

```mermaid
graph LR
    T01["T01 项目基础设施与双端骨架<br/>(M1 · P0 · M)"]
    T02["T02 后端数据层+认证+项目/数据集CRUD<br/>(M1 · P0 · L)"]
    T03["T03 上传/文件/导入导出+前端主链路<br/>(M1 · P0 · L)"]
    T04["T04 智能标注闭环 VLM/SAM/Canvas/审核/血缘/金标准<br/>(M2 · P0 · L)"]
    T05["T05 训练串行队列+AutoPipeline+端到端集成<br/>(M3 · 参考 · L)"]

    T01 --> T02
    T01 --> T03
    T02 --> T03
    T02 --> T04
    T03 --> T04
    T04 -.->|M3 开工| T05

    style T01 fill:#161A20,stroke:#4C8DFF,color:#E8EBEF
    style T02 fill:#161A20,stroke:#4C8DFF,color:#E8EBEF
    style T03 fill:#161A20,stroke:#4C8DFF,color:#E8EBEF
    style T04 fill:#161A20,stroke:#FF9147,color:#E8EBEF
    style T05 fill:#161A20,stroke:#565E6B,color:#A7B0BD
```

> 依赖说明：T03/T04 均直接或间接依赖 T01；T04 需 T03 的导入导出与素材链路（自动标注作用于已入库图片）。建议施工节奏：T01→T02→T03 完成后前端已有可演示主链路；T04 为 M2 核心并跑本次端到端验收（止于导出）。T05 为 M3 任务（虚线），依赖 T01~T04 全部完成，其训练触发依赖 T04 的自动标注服务与 GPU 模型池（AutoPipeline 阶段 1 复用）。

---

*本文档与 `docs/design/sequence-diagram.mermaid`、`docs/design/class-diagram.mermaid` 共同构成 M1+M2 施工依据；变更须经架构师修订版本号。*




