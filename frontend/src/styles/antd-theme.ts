/**
 * Ant Design Design Token ↔ MarkFlow tokens.css 逐项映射（设计文档 §1.3.1）。
 *
 * 实现方式：导出 darkTheme / lightTheme 两个静态 ThemeConfig（token + components 两级），
 * 由 Pinia ui store 经 <a-config-provider :theme> 注入；不使用 AntD v5 cssVar 模式
 * （避免与自绘 CSS 变量层双轨漂移）。
 *
 * 数值以原型 assets/tokens.css 为唯一事实源（暗色为基准，亮色为 [data-theme="light"] 映射）。
 *
 * ant-design-vue v4 适配说明（经 node_modules 类型与样式源码逐项核验）：
 * - 全局 token 采用 AliasToken（与 AntD v5 同名同义），下表颜色/字号/圆角/间距/动效全部落地；
 * - 组件级采用「组件作用域 alias token」（cssinjs 的 components.X 覆盖，运行时生效且类型合法）：
 *   Button 主按钮反色（colorPrimary 作按钮底 + colorTextLightSolid 作反字）、
 *   Input/Select 输入井（colorBgContainer）、Segmented 分段控件（colorBgLayout/colorBgElevated/colorTextLabel）；
 * - Menu / Tooltip 使用 v4 原生组件 token（Menu: colorItemXxx/colorActiveBarXxx/radiusItem 等；
 *   menuItemHeight 非公开类型 token，其 32px 由 global.css 覆写落地）；
 * - v4 未提供 v5 式 Table/Modal/Pagination/Steps/Tabs 组件 token（TS 类型未声明），
 *   按设计 §1.3.1「不可用时退化为 CSS 覆写」的口径，随 T03 数据表落地时在 global.css 覆写；
 * - 设计表 lineWidthFocus=2 在 v4 无同名 token，取别名 token controlOutlineWidth=2（语义一致）。
 */

import { theme } from 'ant-design-vue';
import type { ThemeConfig } from 'ant-design-vue/es/config-provider/context';

/** 与 tokens.css --font-sans 同栈。 */
const FONT_SANS =
  '"Inter","SF Pro Text",-apple-system,"Segoe UI Variable Text","Segoe UI",' +
  '"PingFang SC","Microsoft YaHei UI","Microsoft YaHei",' +
  '"Source Han Sans SC","Noto Sans CJK SC",system-ui,sans-serif';

/** 暗色基准（tokens.css :root, [data-theme="dark"]）。 */
export const darkTheme: ThemeConfig = {
  algorithm: theme.darkAlgorithm,
  token: {
    // 品牌 / accent（--accent 系；主按钮反色见 components.Button）
    colorPrimary: '#4C8DFF',
    colorPrimaryHover: '#6EA6FF',
    colorPrimaryText: '#6EA6FF',
    colorPrimaryBg: 'rgba(76,141,255,.12)',
    colorPrimaryBorder: 'rgba(76,141,255,.35)',
    colorLink: '#6EA6FF',
    // 语义状态
    colorInfo: '#4C8DFF',
    colorSuccess: '#3DD68C',
    colorWarning: '#F5A524',
    colorError: '#F2555A',
    // 文字
    colorText: '#E8EBEF',
    colorTextSecondary: '#A7B0BD',
    colorTextTertiary: '#78828F',
    colorTextQuaternary: '#565E6B',
    colorTextDisabled: '#565E6B',
    colorTextHeading: '#E8EBEF',
    // 主色底上的反字（--text-inverse；v4 Button 无 primaryColor 组件 token，走 alias）
    colorTextLightSolid: '#0B0D10',
    // 描边
    colorBorder: '#22262E',
    colorBorderSecondary: 'rgba(255,255,255,.06)',
    controlOutline: 'rgba(76,141,255,.35)',
    // 设计表 lineWidthFocus=2（v4 无同名 token，取 controlOutlineWidth）
    controlOutlineWidth: 2,
    // 背景阶梯
    colorBgLayout: '#0B0D10',
    colorBgContainer: '#101317',
    colorBgElevated: '#161A20',
    colorBgSpotlight: '#090A0C',
    colorBgMask: 'rgba(5,6,8,.72)',
    colorFill: '#1B2028',
    colorFillSecondary: '#232935',
    // 字体 / 字号（界面基准 13px，必须压到 AntD 默认 14 之下）
    fontFamily: FONT_SANS,
    fontSize: 13,
    fontSizeSM: 12,
    fontSizeLG: 14,
    fontSizeXL: 16,
    fontSizeHeading1: 20,
    fontSizeHeading2: 24,
    fontSizeHeading3: 16,
    // 圆角（上限 8px）
    borderRadius: 6,
    borderRadiusSM: 4,
    borderRadiusLG: 8,
    borderRadiusXS: 2,
    // 描边宽
    lineWidth: 1,
    // 间距（4px 基准）
    paddingXS: 8,
    paddingSM: 12,
    padding: 16,
    paddingLG: 24,
    // 控件高度
    controlHeight: 32,
    controlHeightSM: 24,
    controlHeightLG: 36,
    // 动效（--dur-* 120/180/240ms，单位秒）
    motionDurationFast: '120ms',
    motionDurationMid: '180ms',
    motionDurationSlow: '240ms',
  },
  components: {
    // 主按钮反色（原型关键决策 1）：白底黑字，禁 accent 底白字。
    // v4 Button 无 v5 式 primaryBg/primaryColor 组件 token，用组件作用域 alias 实现：
    // colorPrimary 作按钮底（--text-primary）、colorTextLightSolid 作反字（--text-inverse）、
    // colorPrimaryHover 提亮一档；defaultBg=--bg-elevated / defaultBorderColor=--border-strong / defaultColor=--text-primary。
    Button: {
      colorPrimary: '#E8EBEF',
      colorPrimaryHover: '#FFFFFF',
      colorTextLightSolid: '#0B0D10',
      colorBgContainer: '#161A20',
      colorBorder: '#323844',
      colorText: '#E8EBEF',
    },
    // 输入井：--bg-inset；占位符 --text-muted
    Input: {
      colorBgContainer: '#090A0C',
      colorTextPlaceholder: '#565E6B',
    },
    Select: {
      colorBgContainer: '#090A0C',
      colorTextPlaceholder: '#565E6B',
    },
    // 分段控件（顶栏中/EN）：track=--bg-inset、选中=--bg-active、文字=--text-secondary
    Segmented: {
      colorBgLayout: '#090A0C',
      colorBgElevated: '#232935',
      colorTextLabel: '#A7B0BD',
    },
    // Tabs：文字=--text-secondary（hover/选中色由 v4 内部推导，ink bar 走全局 colorPrimary）
    Tabs: {
      colorText: '#A7B0BD',
    },
    // 侧导航 Menu（v4 原生组件 token）：选中左侧 2px accent 条走全局 colorPrimary
    Menu: {
      radiusItem: 4,
      colorItemText: '#A7B0BD',
      colorItemTextSelected: '#E8EBEF',
      colorItemBg: 'transparent',
      colorItemBgHover: '#1B2028',
      colorItemBgSelected: '#232935',
      colorSubItemBg: '#101317',
      colorActiveBarWidth: 2,
      colorActiveBarHeight: 16,
      colorActiveBarBorderSize: 1,
    },
    // 弹层底色（--bg-elevated）；阴影由 global.css 覆写为 --shadow-popover
    Tooltip: {
      colorBgDefault: '#161A20',
    },
  },
};

/** 亮色映射（tokens.css [data-theme="light"] + defaultAlgorithm）。 */
export const lightTheme: ThemeConfig = {
  algorithm: theme.defaultAlgorithm,
  token: {
    colorPrimary: '#2F6FE4',
    colorPrimaryHover: '#1F5FD0',
    colorPrimaryText: '#1F5FD0',
    colorPrimaryBg: 'rgba(47,111,228,.08)',
    colorPrimaryBorder: 'rgba(47,111,228,.32)',
    colorLink: '#1F5FD0',
    colorInfo: '#2F6FE4',
    colorSuccess: '#12885B',
    colorWarning: '#B26B00',
    colorError: '#C8363C',
    colorText: '#101317',
    colorTextSecondary: '#4C5666',
    colorTextTertiary: '#6B7583',
    colorTextQuaternary: '#9AA3B0',
    colorTextDisabled: '#9AA3B0',
    colorTextHeading: '#101317',
    colorTextLightSolid: '#FFFFFF',
    colorBorder: '#E3E7ED',
    colorBorderSecondary: 'rgba(16,19,23,.06)',
    controlOutline: 'rgba(47,111,228,.32)',
    controlOutlineWidth: 2,
    colorBgLayout: '#F7F8FA',
    colorBgContainer: '#FFFFFF',
    colorBgElevated: '#FFFFFF',
    colorBgSpotlight: '#F1F3F6',
    colorBgMask: 'rgba(16,19,23,.40)',
    colorFill: '#F1F3F6',
    colorFillSecondary: '#E8ECF2',
    fontFamily: FONT_SANS,
    fontSize: 13,
    fontSizeSM: 12,
    fontSizeLG: 14,
    fontSizeXL: 16,
    fontSizeHeading1: 20,
    fontSizeHeading2: 24,
    fontSizeHeading3: 16,
    borderRadius: 6,
    borderRadiusSM: 4,
    borderRadiusLG: 8,
    borderRadiusXS: 2,
    lineWidth: 1,
    paddingXS: 8,
    paddingSM: 12,
    padding: 16,
    paddingLG: 24,
    controlHeight: 32,
    controlHeightSM: 24,
    controlHeightLG: 36,
    motionDurationFast: '120ms',
    motionDurationMid: '180ms',
    motionDurationSlow: '240ms',
  },
  components: {
    Button: {
      colorPrimary: '#101317',
      colorPrimaryHover: '#1B2028',
      colorTextLightSolid: '#FFFFFF',
      colorBgContainer: '#FFFFFF',
      colorBorder: '#CFD6E0',
      colorText: '#101317',
    },
    Input: {
      colorBgContainer: '#F1F3F6',
      colorTextPlaceholder: '#9AA3B0',
    },
    Select: {
      colorBgContainer: '#F1F3F6',
      colorTextPlaceholder: '#9AA3B0',
    },
    Segmented: {
      colorBgLayout: '#F1F3F6',
      colorBgElevated: '#E8ECF2',
      colorTextLabel: '#4C5666',
    },
    Tabs: {
      colorText: '#4C5666',
    },
    Menu: {
      radiusItem: 4,
      colorItemText: '#4C5666',
      colorItemTextSelected: '#101317',
      colorItemBg: 'transparent',
      colorItemBgHover: '#F1F3F6',
      colorItemBgSelected: '#E8ECF2',
      colorSubItemBg: '#FFFFFF',
      colorActiveBarWidth: 2,
      colorActiveBarHeight: 16,
      colorActiveBarBorderSize: 1,
    },
    Tooltip: {
      colorBgDefault: '#FFFFFF',
    },
  },
};
