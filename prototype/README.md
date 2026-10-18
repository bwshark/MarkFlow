# MarkFlow · YOLO 智能标注与训练工具 — 产品原型

依据《YOLO 智能标注与训练工具需求规格说明书 v2.1》设计的多屏高保真原型。纯 HTML/CSS/JS，**零外部依赖**，双击 `index.html` 即可在浏览器中浏览。

## 打开方式

直接双击 `index.html`。左侧导航可跳转全部 23 屏；顶栏右上角有亮/暗主题切换、中英切换。
导入映射弹窗入口：`dataset.html` 右上「导入」按钮（也可直接访问 `dataset.html#import` 预览）。

## 屏幕清单

### 第一批（主流程）

| 文件 | 屏幕 | 说明 |
|---|---|---|
| `login.html` | 登录 | 角色切换、品牌区（唯一不做全流程的页面） |
| `index.html` | 总览 Cockpit | 飞轮闭环条、六项质量门槛、待办队列、血缘事件流 |
| `dataset.html` | 数据集详情 | 样本网格（30 tile）、类别/域分布、长尾清单、隔离区、导出、**导入映射弹窗（F-P0-06）** |
| `annotate.html` | **标注工作台** | 三栏 Canvas：样本带 / 画布 / 标注列表 + 检视器 |
| `review.html` | 审核台 | 双栏 diff、差异账本、驳回原因、仲裁态 |
| `train.html` | 训练队列 | 串行轨道（running/queued/recovering/failed/cancelled）、loss 曲线、日志流 |
| `eval.html` | 评估报告 | mAP+Bootstrap CI、PR 曲线、混淆矩阵、ECE 校准、TIDE 归因、McNemar 对比 |
| `quality.html` | 质量看板 | IAA 逐类下钻、置信度直方图、噪声三态、长尾与脏数据 |
| `flywheel.html` | 推荐清单 | 主动学习 score 排序、推荐理由、轮次收益阶梯、收敛判定 |
| `golden.html` | 金标准与回归门禁 | 双盲进度、逐类覆盖、**FAIL 门禁拦截带**、历史回归记录 |
| `pipeline.html` | 一键流水线 | 三步 stepper、配置摘要、运行日志、产物审计（AutoPipeline，F-P0-16） |

### 第二批（P0 主链路与配套）

| 文件 | 屏幕 | 说明 |
|---|---|---|
| `projects.html` | 项目列表 | 任务类型徽标、隔离态、盲测对照、归档；筛选条 |
| `project-new.html` | 新建项目向导 | 3 步 stepper、**任务类型锁定卡**（detection / segmentation）、锁定后连锁影响 |
| `auto-annotate.html` | 自动标注 | 引擎选择、ontology 类别文本映射、阈值与 NMS、作用范围、预跑样本、历史运行 |
| `upload.html` | 上传管理 | 拖放区 + 白名单/配额校验、传输队列、**分片网格与断点续传**、历史上传 |
| `files.html` | 文件管理 | 目录导航 + 文件树、指纹/归属、预览面板（元数据 + SHA-256）、目录占用 |
| `lineage.html` | 快照与血缘 | 快照历史（指纹冻结）、**五跳血缘链**、按来源聚合血缘查询、schema 演进迁移 |
| `users.html` | 用户成员 | 用户列表（RBAC，操作列含编辑）、项目成员（项目内角色优先）、待处理邀请、登录与安全、操作审计日志 |

### 第三批（P1 深度能力）

| 文件 | 屏幕 | 说明 |
|---|---|---|
| `video.html` | 视频标注工作台 | 两级模式（抽帧 / 跟踪）、关键帧策略（场景切换 / 运动变化 / 固定间隔）+ SSIM 去重、时间轴刻度、SAM3 传播、抽查修正清单 |
| `models.html` | 模型版本 | 版本列表（指标快照 + CI + 盲测）、指标对比表、ONNX 导出记录、版本演进时间线、发布/回滚门禁 |
| `experiments.html` | 实验记录 | 快照 ID + 种子 + 超参 + 权重指纹 + 指标 CI、**一键复现清单**（含待确认项）、MLflow / DVC 关联 |

### 第四批（设置域完善）

| 文件 | 屏幕 | 说明 |
|---|---|---|
| `roles.html` | 用户角色 | 内置角色清单（5 角色 · 8 次分配）、权限矩阵（自 users.html 迁入）、角色详情（QUALITY_ENGINEER 权限明细与持有用户）、两级角色与变更记录 |
| `settings.html` | 系统设置 | 通用（语言 / 主题 / 时区 / 落地页 / 分页）、存储与配额（128.4 / 200 GB 四项占用）、推理与训练（拓扑 A/B · GPU · 模型池）、安全与审计、系统信息、通知、危险操作 |
| `users.html` | 用户成员（重构） | 新增待处理邀请与操作审计日志面板，填补双栏空白；角色权限矩阵整体迁至 roles.html；操作列补「编辑」 |

## 设计系统

**MarkFlow Graphite**（Linear 谱系定制）：石墨中性底 + 1px 发丝描边 + 零阴影 + 13px 密度 + 等宽数字。彩色预算全部让给数据本身，品牌蓝仅用于 2px 指示条、聚焦环与链接。

两条不可违反的编码规则：

1. **来源用色相**：6 色 Provenance 固定映射（`manual` 白 / `vlm_rex` 橙 / `sam21` 青柠 / `al_recommend` 粉 / `import` 板岩 / `track` 青绿），8px 圆点 + 2px 描边。
2. **置信度用线型**：≥0.7 实线 / 0.4–0.7 虚线 / <0.4 虚线 + 45° 斜纹。两者永不同时占用填充面积。

状态语义唯一且色 + 形状双编码：任务（queued / running / succeeded / failed / cancelled / recovering）、金标准（draft / arbitrated / frozen）、门禁（pass / fail）、噪声（suspect / filtered / downweighted）。

可追溯性：凡出现标签或数据集处，`source` + `fingerprint` 必在一跳内可见（列表 12 位十六进制，详情完整值）。

令牌见 `assets/tokens.css`（含亮色映射），组件与页面样式见 `assets/app.css`，外壳注入见 `assets/shell.js`。

## 说明与边界

- 仅桌面端 1440 基准，未做移动端适配。
- 图表全部为手写内联 SVG，示例数据在各页之间保持自洽（同一个数据集、快照、模型版本贯穿全站）。
- 不做真实交互逻辑：SSE、上传进度、绘图均为静态示意；开关 / 下拉 / 分段控件仅切视觉态。
- P2 能力（多模型并行对比、部署发布、摄像头实时流、WBF 融合、失败案例库、类别字典管理）尚未建屏。
- 底图为 AI 生成的牧场监控帧，仅用于示意数据形态（水印已裁掉）。

## 过程文档

`_design/01-requirements.md`（需求摘要与信息架构）、`_design/02-design-system.md`（设计系统与令牌）、`_design/03-review.md`（五维质量评审报告）。
