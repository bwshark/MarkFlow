/**
 * vue-i18n 实例（设计 §8.7）。
 * - Composition API 模式（legacy: false），fallback = zh-CN；
 * - 初始语言读 localStorage（mf-locale），与 stores/ui.ts 写入口径一致；
 * - AntD locale 联动：resolveAntdLocale() 供 <a-config-provider :locale> 使用。
 */

import { createI18n } from 'vue-i18n';
import antdEnUS from 'ant-design-vue/es/locale/en_US';
import antdZhCN from 'ant-design-vue/es/locale/zh_CN';

import enMessages from '@/locales/en-US';
import zhMessages from '@/locales/zh-CN';

export const SUPPORTED_LOCALES = ['zh-CN', 'en-US'] as const;

export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number];

export const LOCALE_STORAGE_KEY = 'mf-locale';

const FALLBACK_LOCALE: SupportedLocale = 'zh-CN';

function isSupportedLocale(value: string | null): value is SupportedLocale {
  return value !== null && (SUPPORTED_LOCALES as readonly string[]).includes(value);
}

function readStoredLocale(): SupportedLocale {
  try {
    const stored = localStorage.getItem(LOCALE_STORAGE_KEY);
    if (isSupportedLocale(stored)) {
      return stored;
    }
  } catch {
    // 隐私模式等场景下 localStorage 不可用时静默降级
  }
  return FALLBACK_LOCALE;
}

const i18n = createI18n({
  legacy: false,
  globalInjection: false,
  locale: readStoredLocale(),
  fallbackLocale: FALLBACK_LOCALE,
  messages: {
    'zh-CN': zhMessages,
    'en-US': enMessages,
  },
});

/** 将应用语言映射为 AntD 组件语言包（ConfigProvider locale）。 */
export function resolveAntdLocale(locale: string): typeof antdZhCN {
  return locale === 'en-US' ? antdEnUS : antdZhCN;
}

export default i18n;
