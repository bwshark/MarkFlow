# 02 · 设计系统与设计令牌（Phase 2 交付物）

> 上游：`01-requirements.md`（Phase 1 定稿）
> 下游：原型构建师（直接复制第 3、4 节 CSS 变量与组件规格）
> 结论：主推 **Linear 谱系 → 定制为「MarkFlow Graphite」**，配自建 Provenance 语义层。

---

## 一、候选方案对比

| 方案 | 设计系统 | 匹配度 | 典型气质 | 为什么匹配 | 潜在风险 |
|---|---|---|---|---|---|
| **A** | **Linear** | ★★★★★ | 精密、克制、快 | 深色为第一公民、1px 发丝描边代替阴影、13px 小字号高密度、键盘优先、中性石墨底让彩色数据成为唯一亮色 | 品牌紫（#5E6AD2）必须换成非紫 accent；同一套"发丝+圆角卡"用满 10 屏会趋同，需要靠 Provenance/状态色拉开层次 |
| B | ClickHouse | ★★★★☆ | 工程、硬核、遥测 | 近黑底 + 高饱和信号色，天生为表格/时序/分布图设计，数字密度容忍度极高 | 品牌黄 #FFCC01 与 warning 语义正面冲突；整体偏"运维监控"而不是"编辑器"，画布类页面会失衡 |
| C | Vercel | ★★★★☆ | 极简、冷静、权威 | 双色对比（黑/白）+ Geist Mono 数字，数值权威感最强，最省装饰 | 骨架是为营销站与部署列表设计的，缺少中密度操作台所需的 hover/selected 三态；过冷，长时间标注易疲劳 |

**排除说明**：Sentry / PostHog / Supabase（品牌紫绿、营销感重）；Raycast（消费级深色，圆角与阴影语言不匹配）；Warp（终端块状语言强，但会把标注画布衬得像终端）。

---

## 二、主推方案：MarkFlow Graphite（Linear 谱系定制）

**一句话**：把 Linear 的"发丝 + 石墨 + 13px 密度"作为壳，把彩色预算全部让给 `source`（Provenance 6 色）与 `status`（4 组状态），品牌色退到"只有 2px 指示条和一束聚焦光"。

### 视觉主题（9 段结构 · 摘要）

**Philosophy**：界面不发言，数据发言。
**Direction**：tech-utility, data-dense, hairline-instrumented, dark-first。
**Personality**：精密、可信、可审计、可复现。

### 关键决策（构建师必须遵守）

1. **主按钮 = 白底黑字**（`#E8EBEF` / `#0B0D10`），不用 accent 底。原因：`#4C8DFF` 上放白字只有 3.2:1，不达 AA。accent 只用于 2px 指示条、聚焦环、链接、图表色 1。
2. **0 阴影政策**：所有分层靠 `--bg-*` 阶梯 + `1px --border-hairline`。唯一允许的投影是浮层（drawer/modal/popover/command palette）的 `--shadow-overlay`。
3. **Provenance 用色相 + 圆点 + 2px 描边**；`confidence` 用**线型**（≥0.7 实线 / 0.4–0.7 虚线 / <0.4 虚线 + 斜纹 20% 填充）。两者永不同时占用"填充面积"。
4. **Provenance 色永不做大面积填充**（≤40px），状态色永不做细描边——这是两套色不打架的唯一保险。
5. **数字全部 `tabular-nums`**，右对齐；指标名不翻译（mAP50-95 / Kappa / ECE / TIDE）。
6. 圆角上限 **8px**，卡片 6px，控件 4px，状态徽标 4px（不用全胶囊，胶囊只留给 `pass/fail` 大徽标与计数 chip）。

### Provenance 6 色（品牌资产 #1）

| key | 语义 | 深色主色 | 深色 8% 底 | 亮色主色 | 理由 |
|---|---|---|---|---|---|
| `manual` | 人工标注 | `#E9ECF1` | `rgba(233,236,241,.08)` | `#3D444F` | 中性白＝"人是最可信来源"，不占色相 |
| `vlm_rex` | VLM Rex-Omni 自动 | `#FF9147` | `rgba(255,145,71,.10)` | `#C25E1E` | 暖橙＝机器代劳，与 danger 红靠明度+线宽区分 |
| `sam21` | SAM2.1 分割 | `#A3E635` | `rgba(163,230,53,.10)` | `#5F8C0E` | 黄绿＝生长/掩膜，与 success 绿差 78° 色相 |
| `al_recommend` | 主动学习推荐 | `#F46FB0` | `rgba(244,111,176,.10)` | `#B93A82` | 品红＝"被推荐的下一步"，全站唯一粉 |
| `import` | 外部导入 | `#8C93A8` | `rgba(140,147,168,.10)` | `#5F6B7D` | 低彩度板岩＝外来/未加工 |
| `track` | 视频跟踪 | `#2DD4BF` | `rgba(45,212,191,.10)` | `#0E8F80` | 青绿＝时间连续性（P1，低频） |

六色色相间隔：0°(中性) / 27° / 78° / 173° / 330° / 226°(低彩)。与状态色（red 5° / amber 42° / green 158° / blue 215°）无一"同色相+同明度"。

### 质量门槛徽标（品牌资产 #2）

`pass` = `#3DD68C` 填充 12% + `1px #3DD68C` @32% + 对勾；`fail` = `#F2555A` 同构 + 叉。
**大徽标**（门禁结果）：h 32、padding 0 12、radius 6、2px 描边、12px/600 大写 + 字距 .08em；**普通徽标**：h 20、11px/500。
全站 `pass/fail` 只允许出现在这两个组件里，且永远带文字，不单用颜色。

---

## 三、设计令牌（可直接复制）

```css
/* ============================================================
   MarkFlow Graphite · Design Tokens v1.0
   4px grid · dark-first · hairline · tabular numerals
   ============================================================ */
:root, [data-theme="dark"] {
  /* ---------- 背景阶梯（6 级 + 井 + 遮罩） ---------- */
  --bg-app:        #0B0D10;   /* 应用底、页面间沟槽 */
  --bg-inset:      #090A0C;   /* 输入井、日志、代码块、表头 */
  --bg-surface:    #101317;   /* 一级面板（导航、列表、卡片底） */
  --bg-elevated:   #161A20;   /* 二级：卡片、浮层、工具栏、弹层 */
  --bg-hover:      #1B2028;   /* hover 态（叠加色） */
  --bg-active:     #232935;   /* selected / pressed */
  --bg-scrim:      rgba(5,6,8,.72);
  --bg-canvas:     #15171A;   /* 标注画布专用，可切 3 档：深黑/中灰/浅灰 */

  /* ---------- 描边（发丝） ---------- */
  --border-hairline: #22262E;  /* 全站唯一默认描边 1px */
  --border-soft:     rgba(255,255,255,.06); /* 卡内分隔、表格行线 */
  --border-strong:   #323844;  /* 输入框、需强调的容器 */
  --border-focus:    #4C8DFF;
  --border-w:        1px;

  /* ---------- 前景文字（4 级 + 反色） ---------- */
  --text-primary:   #E8EBEF;   /* 标题、数值、正文主 */
  --text-secondary: #A7B0BD;   /* 说明、次要信息 8.6:1 */
  --text-tertiary:  #78828F;   /* 元信息、表头、单位 4.7:1 */
  --text-muted:     #565E6B;   /* 仅 disabled / 占位 2.8:1 */
  --text-inverse:   #0B0D10;
  --text-link:      #6EA6FF;   /* 7.5:1 */

  /* ---------- 品牌 / accent ---------- */
  --accent:         #4C8DFF;   /* 2px 指示条、聚焦环、图表色 1 */
  --accent-hover:   #6EA6FF;
  --accent-text:    #6EA6FF;   /* 文字/图标用（提亮过 AA） */
  --accent-subtle:  rgba(76,141,255,.12);
  --accent-border:  rgba(76,141,255,.35);
  --accent-contrast:#FFFFFF;

  /* ---------- 语义状态 ---------- */
  --success:        #3DD68C;
  --success-text:   #4FE39B;
  --success-subtle: rgba(61,214,140,.12);
  --success-border: rgba(61,214,140,.32);

  --warning:        #F5A524;
  --warning-text:   #FFB948;
  --warning-subtle: rgba(245,165,36,.12);
  --warning-border: rgba(245,165,36,.32);

  --danger:         #F2555A;
  --danger-text:    #FF6B70;
  --danger-subtle:  rgba(242,85,90,.12);
  --danger-border:  rgba(242,85,90,.34);

  --info:           #4C8DFF;
  --info-text:      #6EA6FF;
  --info-subtle:    rgba(76,141,255,.12);
  --info-border:    rgba(76,141,255,.35);

  --neutral:        #8C93A8;   /* 中性态（queued / draft） */
  --neutral-subtle: rgba(140,147,168,.12);
  --neutral-border: rgba(140,147,168,.30);

  /* ---------- 数据集类型色 ---------- */
  --type-detection:    #4C8DFF;
  --type-detection-bg: rgba(76,141,255,.12);
  --type-segmentation:    #7DD3FC;
  --type-segmentation-bg: rgba(125,211,252,.12);

  /* ---------- Provenance 6 色（品牌资产 #1） ---------- */
  --prov-manual:            #E9ECF1;  --prov-manual-bg:        rgba(233,236,241,.08);
  --prov-vlm-rex:           #FF9147;  --prov-vlm-rex-bg:       rgba(255,145,71,.10);
  --prov-sam21:             #A3E635;  --prov-sam21-bg:         rgba(163,230,53,.10);
  --prov-al-recommend:      #F46FB0;  --prov-al-recommend-bg:  rgba(244,111,176,.10);
  --prov-import:            #8C93A8;  --prov-import-bg:        rgba(140,147,168,.10);
  --prov-track:             #2DD4BF;  --prov-track-bg:         rgba(45,212,191,.10);
  --prov-dot-size:          8px;
  --prov-stroke-w:          2px;

  /* ---------- 状态组（4 组固定映射） ---------- */
  /* ① 运行态 */
  --st-queued:    var(--neutral);        /* 空心圆环 */
  --st-running:   var(--info);           /* 半环 + 1.6s 自转 */
  --st-succeeded: var(--success);        /* 对勾实心 */
  --st-failed:    var(--danger);         /* 叉实心 */
  --st-cancelled: var(--text-muted);     /* 斜杠 */
  --st-recovering:var(--warning);        /* 弧形 + 虚线描边 */
  /* ② 标注生命周期 */
  --lc-draft:      #8C93A8;              /* 虚线空心 */
  --lc-arbitrated: var(--info);          /* 实心双勾 */
  --lc-frozen:     #E9ECF1;              /* 实心 + 锁 */
  /* ③ 门槛 */
  --gate-pass: var(--success);
  --gate-fail: var(--danger);
  /* ④ 噪声态 */
  --nz-suspect:     #F5A524;             /* 三角 + 问号 */
  --nz-filtered:    #6B7280;             /* 划掉/eye-off */
  --nz-downweighted:#8C93A8;             /* 向下箭头 + 50% 点 */

  /* ---------- 图表色序（深底可辨，与 Provenance 不冲突） ---------- */
  --chart-1:  #4C8DFF;
  --chart-2:  #2DD4BF;
  --chart-3:  #F5A524;
  --chart-4:  #F46FB0;
  --chart-5:  #A3E635;
  --chart-6:  #7DD3FC;
  --chart-7:  #FF9147;
  --chart-8:  #3DD68C;
  --chart-9:  #B0B7C3;
  --chart-10: #E8EBEF;
  /* 混淆矩阵 / 热力（序数 6 阶，0→max） */
  --heat-0: #10171F; --heat-1: #16304F; --heat-2: #1E4A85;
  --heat-3: #2C6FD1; --heat-4: #4C8DFF; --heat-5: #8FC0FF;
  /* TIDE：FP 族走冷色、FN 族走暖色，图例天然分区 */
  --tide-fp-cls:#4C8DFF; --tide-fp-loc:#2C6FD1;
  --tide-fp-dupe:#7DD3FC; --tide-fp-bkg:#2DD4BF;
  --tide-fn-miss:#F5A524; --tide-fn-loc:#FF9147;
  /* 图表栅格与轴 */
  --chart-grid: rgba(255,255,255,.06);
  --chart-axis: #78828F;
  --chart-band: rgba(76,141,255,.10);   /* CI 误差带 */

  /* ---------- 排版 ---------- */
  --font-sans: "Inter","SF Pro Text",-apple-system,"Segoe UI Variable Text","Segoe UI",
               "PingFang SC","Microsoft YaHei UI","Microsoft YaHei",
               "Source Han Sans SC","Noto Sans CJK SC",system-ui,sans-serif;
  --font-mono: "JetBrains Mono","IBM Plex Mono","Cascadia Mono","SF Mono",
               Consolas,"Roboto Mono",ui-monospace,monospace;

  --fs-11: 11px;  /* 标注级：表头/徽标/单位/轴标签 */
  --fs-12: 12px;  /* 表格单元、元信息、辅助说明 */
  --fs-13: 13px;  /* 界面基准：正文、导航、按钮 */
  --fs-14: 14px;  /* 强调正文、卡片标题 */
  --fs-16: 16px;  /* 区块标题 */
  --fs-20: 20px;  /* 页面标题 */
  --fs-24: 24px;  /* 指标 M（卡内次级数字） */
  --fs-32: 32px;  /* 指标 L（首屏主数值） */
  --fs-40: 40px;  /* 指标 XL（Cockpit 唯一 hero 数字） */

  --lh-tight: 1.15;  /* 24/32/40 大数字 */
  --lh-snug:  1.3;   /* 标题 */
  --lh-base:  1.45;  /* 正文 */
  --lh-table: 1.2;   /* 表格单元 */
  --ls-caps:  .06em; /* 11px 大写标签 */
  --ls-wide:  .08em; /* 大号 pass/fail 徽标 */

  --fw-regular: 400; --fw-medium: 500; --fw-semibold: 600; --fw-bold: 700;

  /* ---------- 间距（4px 基准） ---------- */
  --sp-0:0; --sp-1:2px; --sp-2:4px; --sp-3:6px; --sp-4:8px;
  --sp-5:12px; --sp-6:16px; --sp-7:20px; --sp-8:24px;
  --sp-9:32px; --sp-10:40px; --sp-11:48px; --sp-12:64px;

  /* ---------- 尺寸常量（桌面 1440 基准） ---------- */
  --nav-w: 224px;
  --nav-w-collapsed: 56px;
  --topbar-h: 48px;
  --page-pad: 24px;      /* 内容区外 padding（宽屏 32px） */
  --card-pad: 16px;
  --section-gap: 20px;
  --row-h: 36px;         /* 表格标准行高 */
  --row-h-dense: 32px;   /* 密度模式 */
  --ctrl-h: 32px;        /* 按钮/输入标准高 */
  --ctrl-h-sm: 24px;
  --ctrl-h-lg: 36px;
  --col-gutter: 16px;
  --grid-cols: 12;
  --icon-sm: 14px; --icon-md: 16px; --icon-lg: 20px;
  --sidebar-item-h: 32px;

  /* ---------- 圆角（上限 8px） ---------- */
  --radius-xs: 2px;   /* chip、标签内部 */
  --radius-sm: 4px;   /* 按钮、输入、导航项、工具按钮 */
  --radius-md: 6px;   /* 卡片、面板、门禁横幅、训练轨道卡 */
  --radius-lg: 8px;   /* drawer / modal / 命令面板 */
  --radius-pill: 999px; /* 仅 pass/fail 大徽标与计数 chip */

  /* ---------- 层级 / 投影（唯一例外） ---------- */
  --shadow-none: none;
  --shadow-overlay: 0 16px 48px -12px rgba(0,0,0,.72), 0 0 0 1px rgba(255,255,255,.06);
  --shadow-popover: 0 8px 24px -8px rgba(0,0,0,.60), 0 0 0 1px rgba(255,255,255,.06);

  --z-base:0; --z-sticky:10; --z-dropdown:100; --z-drawer:200;
  --z-modal:300; --z-toast:400; --z-tooltip:500;

  /* ---------- 动效（克制） ---------- */
  --dur-fast: 120ms; --dur-base: 180ms; --dur-slow: 240ms;
  --ease: cubic-bezier(.2,.8,.2,1);
  --pulse-cycle: 1.6s;
}

/* ============================================================
   亮色映射（核心 12 + 派生）；亮色只做 token 推导与 1 屏验证
   ============================================================ */
[data-theme="light"] {
  --bg-app:        #F7F8FA;
  --bg-inset:      #F1F3F6;
  --bg-surface:    #FFFFFF;
  --bg-elevated:   #FFFFFF;
  --bg-hover:      #F1F3F6;
  --bg-active:     #E8ECF2;
  --bg-scrim:      rgba(16,19,23,.40);
  --bg-canvas:     #EDEFF3;

  --border-hairline:#E3E7ED;
  --border-soft:    rgba(16,19,23,.06);
  --border-strong:  #CFD6E0;

  --text-primary:  #101317;
  --text-secondary:#4C5666;
  --text-tertiary: #6B7583;
  --text-muted:    #9AA3B0;
  --text-link:     #1F5FD0;

  --accent:        #2F6FE4;  --accent-text:#1F5FD0;
  --accent-subtle: rgba(47,111,228,.08);
  --accent-border: rgba(47,111,228,.32);

  --success:#12885B; --success-subtle:rgba(18,136,91,.08);  --success-border:rgba(18,136,91,.28);
  --warning:#B26B00; --warning-subtle:rgba(178,107,0,.09);  --warning-border:rgba(178,107,0,.28);
  --danger: #C8363C; --danger-subtle: rgba(200,54,60,.08);  --danger-border: rgba(200,54,60,.28);
  --info:   #2F6FE4; --info-subtle:   rgba(47,111,228,.08); --info-border:   rgba(47,111,228,.32);
  --neutral:#5F6B7D; --neutral-subtle:rgba(95,107,125,.08); --neutral-border:rgba(95,107,125,.26);

  --prov-manual:#3D444F;  --prov-vlm-rex:#C25E1E; --prov-sam21:#5F8C0E;
  --prov-al-recommend:#B93A82; --prov-import:#5F6B7D; --prov-track:#0E8F80;

  --type-detection:#2F6FE4; --type-segmentation:#0B7EA8;

  --chart-grid: rgba(16,19,23,.07); --chart-axis:#6B7583;
  --shadow-overlay: 0 16px 40px -12px rgba(16,19,23,.18), 0 0 0 1px rgba(16,19,23,.06);
  --shadow-popover: 0 8px 20px -8px rgba(16,19,23,.16), 0 0 0 1px rgba(16,19,23,.06);
}

/* ============================================================
   基础原子类（构建师可直接引用）
   ============================================================ */
.num { font-family: var(--font-mono); font-variant-numeric: tabular-nums lining-nums; letter-spacing: -.01em; }
.text-caps { font-size: var(--fs-11); font-weight: var(--fw-medium); letter-spacing: var(--ls-caps); text-transform: uppercase; color: var(--text-tertiary); }
.card { background: var(--bg-surface); border: var(--border-w) solid var(--border-hairline); border-radius: var(--radius-md); padding: var(--card-pad); box-shadow: none; }
.focus-ring:focus-visible { outline: none; box-shadow: 0 0 0 1px var(--bg-app), 0 0 0 3px var(--accent-border); }
```

---

## 四、组件规范（8 个高频关键组件）

### 1. 侧边导航项 `nav-item`
- 尺寸：h `--sidebar-item-h`(32px)，padding `0 10px`，gap 8px，radius 4px，图标 16px，item 间距 2px。
- 文字：13px / 500 / `--text-secondary`；分组标题 11px / 500 / `.06em` / `--text-tertiary`，上间距 20px、下 6px。
- 描边：无（靠 hover 底色分层）。左侧选中条：`2px × 16px`、`--accent`、圆角 1px、距左 0。
- 状态：default 透明 → hover `--bg-hover` → active `--bg-active` + 白字 + 左侧条；点击态不缩放。
- 尾部：计数 chip（h18/11px mono/`--bg-elevated`/1px border）右对齐；`running` 任务数用 `--info` 点。
- 折叠态：40×40 居中，仅图标 + tooltip(20ms)；分组标题折叠为 8px 分隔线。

### 2. 数据表 `data-table`
- 外框：1px hairline + radius 6px，`background: --bg-surface`；表头 `--bg-inset`、h 32px、粘性（`--z-sticky`）、下边框 `--border-hairline`。
- 表头文字：11px / 500 / `.06em` / 大写 / `--text-tertiary`；可排序列尾随 10px 三角（仅 hover 显示）。
- 行：h 36px（密度 32px），单元格 padding `0 12px`，行线 `--border-soft`；hover `--bg-hover`，selected `--bg-active` + 左侧 2px accent 条。
- **数值列**：右对齐 + `.num` + 12px；正/负 delta 用 `--success-text`/`--danger-text`，前缀 `+/−`，不改字号。
- **状态徽标位**：首列 checkbox 40px → 主标识列（1fr，含缩略图 24×24 + 名称 13px）→ 数值列（各 88–104px 定宽）→ 状态列 96px（徽标左对齐）→ 溯源列 120px（`source` 点 + `fingerprint` 前 8 位 mono 11px `--text-tertiary`）→ 操作列 72px（仅 hover 显形）。
- 空态：h 160px 居中，11px 大写标题 + 13px secondary 一句 + 一个 ghost 按钮。

### 3. 指标卡 `metric-card`
- 容器：hug，padding 16px，radius 6px，1px hairline，`--bg-surface`；无阴影。
- 层级：① 标签 11px 大写 secondary（可带 `?` 提示）② 数值 32px/`--lh-tight`/600/`.num`/`--text-primary` + 单位 13px tertiary 基线对齐 ③ CI 行 11px `±0.8 · 95% CI` tertiary ④ 迷你趋势 24px 高（线宽 1.5px，`--chart-2`）⑤ 右上角门槛徽标（h 20）。
- 门槛表达：达标→徽标 `pass` + 数字不染色；未达标→徽标 `fail` + 数字 `--danger-text` + 整卡左 2px `--danger` 竖条。
- 变体：`hero`（40px 数字，仅 Cockpit 一处）、`compact`（24px 数字，无趋势线）。

### 4. 状态徽标 `status-badge`（4 组）
- 通用：h 20px（大 32px），padding `0 6px`(大 `0 12px`)，radius 4px（`pass/fail` 大徽标 radius 6px + 2px 描边），字号 11/500（大 12/600 + `.08em` 大写），gap 5px；底色 = 对应 `*-subtle`，描边 1px `*-border`，文字 `*` 提亮版。
- **形状必配**：queued 空心圆 / running 半环 / succeeded 对勾 / failed 叉 / cancelled 斜杠 / recovering 弧 / draft 虚线空心 / arbitrated 双勾 / frozen 锁 / pass 对勾 / fail 叉 / noise 三角-问号 / filtered 划掉 / downweighted 下箭头（点 50% 透明）。
- 强约束：颜色 + 形状 + 文字**三者同时出现**；任一组颜色不得复用于其他语义。

### 5. Provenance 图例 `prov-legend`
- 容器：hug，padding `8px 12px`，radius 6px，1px hairline，`--bg-elevated`（浮于画布时）或透明（内嵌时）。
- 行：h 24px，gap 8px：圆点 8px（`--prov-*`，实心）+ 标签 12px / `--text-secondary` + 计数 11px mono / `--text-tertiary` 右对齐。
- 交互：hover 行底色 `--bg-hover`；点击 = 筛选（选中的行圆点加 2px 同色外环，未选中 40% 透明）；标题行 `"PROVENANCE"` 11px 大写 + 右侧 "全选/仅此" 文字按钮。
- `confidence` 线型图例独立一块（实线 ≥0.7 / 虚线 0.4–0.7 / 斜纹 <0.4），永不与 source 图例合并。
- 全局唯一实例放标注工作台画布右上角，其他页面复用同一组件、只换数据。

### 6. Canvas 工具栏 `canvas-toolbar`
- 容器：h 40px，padding 4px，radius 6px，1px `--border-strong`，`--bg-elevated`，`--shadow-popover`（唯一浮于画布的例外）。
- 按钮：32×32，radius 4px，图标 16px / `--text-secondary`；hover `--bg-hover`；active（当前工具）`--accent-subtle` + 图标 `--accent-text` + 1px `--accent-border`。
- 分组：`4px` 间隔 + 分隔线 `1px × 20px` `--border-hairline`；左组=工具（矩形/多边形/删除/平移/抓手），中组=显示（BBox/Mask/标签/低置信），右组=缩放百分比（12px mono，点击回 100%）+ 适配按钮。
- 快捷提示：hover 240ms 后出 tooltip（h 22，11px，`--bg-elevated`，`--shadow-popover`），内含快捷键 `<kbd>`（h 16，padding 0 4，1px hairline，mono 10px）。

### 7. 门槛门禁横幅 `gate-banner`
- 尺寸：inline h 56px / hero h 72px，padding `16px 20px`，radius 6px，左侧 `3px` 实色竖条（贯穿全高），`background: --danger-subtle` + `1px --danger-border`。
- 结构：左=图标 20px（叉/对勾）→ 中=标题 14px/600 + 副句 12px secondary（写"变更被门禁拦截：金标准 AP −2.1%（−3.4% CI 下限）"这类带数字的原因）→ 右=大号 `fail` 徽标（h 32，pill 或 radius 6）。
- 禁用联动：横幅出现时，下游主按钮 `opacity .4; pointer-events: none`，并在按钮下加 11px tertiary 说明"需先通过回归门禁"；**不使用弹窗**，只用横幅禁止。
- pass 变体：绿色同上，副句写"AP +1.2% · McNemar p=0.03，可发布"。

### 8. 训练轨道卡 `train-track-card`
- 容器：h 76px（含 meta 行则 92px），padding `12px 16px`，radius 6px，1px hairline；卡片间距 8px；左侧 `2px` 状态色竖条（running 才有）。
- 栅格：`20px 状态icon | 1fr 名称+配置 | 96px 进度区 | 88px 位次/ETA`。
- 内容：名称 13px/500 primary + 配置行 11px mono tertiary（`v8m · 100ep · bs16 · 640 · cuda:0`）；进度区=epoch 环 40px（描边 2px，`--chart-grid` 底 + `--accent` 进度）+ 环下 11px mono `42/100`。
- 状态差异：`running` → `--bg-elevated` + accent 竖条 + 环动画；`queued` → `--bg-app` + 文字降为 secondary + 右侧 mono "第 2 位 · 21:40 起"；`failed` → `--danger-subtle` 底 + 徽标 + 右侧"重试"ghost 按钮；`recovering` → `--warning-subtle` + **1px 虚线描边** + 文案"连接中断，正在拉取快照"；`succeeded` → 中性，环变实心对勾。
- 关联徽标行：`dataset_snapshot` / `random_seed` / `noise_aware` 三个 chip（h 18，11px mono，1px hairline），悬停出 fingerprint。

---

## 五、布局与栅格

- 1440 基准：`nav 224 + content 1216`；内容区 `padding 24`，内部 12 列、gutter 16、列宽 ≈ 78。
- 常用切分：指标卡 4 列（3 卡）/ 3 列（4 卡）；主从 8+4；标注工作台 三栏 `160 | 1fr | 320`（左可折 56）；审核台 `1fr | 1fr` 中间 12px 分隔。
- 垂直节奏：页头（h 56：标题 20/600 + 面包屑 12 + 右侧操作）→ 24 → 区块（标题 16/600 上 20 下 12）→ 内容。
- 密度：表格行 36（全局默认），日志/样本列表 32；从不使用 >32px 的行内空白。

## 六、注意事项（Never / Prefer）

**Never**：卡片阴影；>8px 圆角；渐变（含 accent 渐变）；emoji 图标；用颜色单独表达状态；紫色系 accent；营销式 hero 留白；12px 以上行高在白底大面积铺开；图表默认彩虹色序。
**Prefer**：1px 描边 + 背景阶梯；形状 + 颜色 + 文字三重编码；数字右对齐等宽；把彩色预算留给数据；用 `--bg-inset` 反衬"输入/只读"区域。

## 七、响应式

只做 1440 桌面。断点仅三条：≥1600 内容 `--page-pad: 32px`；1280–1599 基准；<1280 侧边栏自动折叠为 56px 图标条 + 标注工作台左栏自动收起。<1024 显示单屏提示"请使用 ≥1280 宽度桌面端"，不做移动布局。英文文案按 +30% 长度预留（导航项、按钮、表头均不断行，超出以 ellipsis + tooltip）。

## 八、给构建师的 6 条硬提醒

1. 主按钮永远 `--text-primary` 底 + `--text-inverse` 字，不要用 accent 底白字。
2. 每屏首屏必须有 ≥1 个"数值 + 门槛徽标"的组合（Cockpit 体现为六项红绿灯）。
3. 任何带 `source` 的位置 1 跳内可见 `fingerprint`（列表用 8 位 mono，详情用完整值 + 复制）。
4. Provenance 只出现在 8px 圆点与 2px 描边上；状态色只出现在徽标与 2px 竖条上，两边不得互换。
5. 图表统一从 `--chart-1` 起按序取色，类别数 >10 时第 11 项起用 `--chart-9` 的 60% 透明，不再新增色相。
6. `recovering`、`arbitrated`、`downweighted` 三个状态最容易被漏，必须在每屏相应位置显式出现一次。
