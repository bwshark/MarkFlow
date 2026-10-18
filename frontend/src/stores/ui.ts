/**
 * UI 状态Store（设计 §2.2）：主题（暗/亮）、语言（中/EN，与 i18n 联动）、侧栏折叠、密度。
 * 持久化口径与原型一致：mf-theme / mf-locale / mf-nav / mf-density（index.html 预置脚本同键）。
 */

import { defineStore } from 'pinia';
import { computed, ref } from 'vue';

import i18n, { LOCALE_STORAGE_KEY, SUPPORTED_LOCALES, type SupportedLocale } from '@/i18n';
import { darkTheme, lightTheme } from '@/styles/antd-theme';

export type ThemeMode = 'dark' | 'light';
export type DensityMode = 'default' | 'compact';

const THEME_STORAGE_KEY = 'mf-theme';
const NAV_STORAGE_KEY = 'mf-nav';
const DENSITY_STORAGE_KEY = 'mf-density';

function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    // 隐私模式等场景下 localStorage 不可用
    return null;
  }
}

function writeStorage(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // 忽略写入失败（不影响内存态）
  }
}

function readTheme(): ThemeMode {
  return readStorage(THEME_STORAGE_KEY) === 'light' ? 'light' : 'dark';
}

function readLocale(): SupportedLocale {
  const stored = readStorage(LOCALE_STORAGE_KEY);
  return SUPPORTED_LOCALES.includes(stored as SupportedLocale)
    ? (stored as SupportedLocale)
    : 'zh-CN';
}

function readDensity(): DensityMode {
  return readStorage(DENSITY_STORAGE_KEY) === 'compact' ? 'compact' : 'default';
}

export const useUiStore = defineStore('ui', () => {
  const theme = ref<ThemeMode>(readTheme());
  const locale = ref<SupportedLocale>(readLocale());
  const sidebarCollapsed = ref<boolean>(readStorage(NAV_STORAGE_KEY) === 'collapsed');
  const density = ref<DensityMode>(readDensity());

  /** 当前主题对应的 AntD ThemeConfig（供 <a-config-provider :theme> 注入）。 */
  const antdTheme = computed(() => (theme.value === 'dark' ? darkTheme : lightTheme));

  function applyTheme(): void {
    document.documentElement.dataset.theme = theme.value;
    writeStorage(THEME_STORAGE_KEY, theme.value);
  }

  function setTheme(next: ThemeMode): void {
    theme.value = next;
    applyTheme();
  }

  function toggleTheme(): void {
    setTheme(theme.value === 'dark' ? 'light' : 'dark');
  }

  function applyLocale(): void {
    i18n.global.locale.value = locale.value;
    document.documentElement.lang = locale.value;
    writeStorage(LOCALE_STORAGE_KEY, locale.value);
  }

  function setLocale(next: SupportedLocale): void {
    locale.value = next;
    applyLocale();
  }

  function toggleSidebar(): void {
    sidebarCollapsed.value = !sidebarCollapsed.value;
    writeStorage(NAV_STORAGE_KEY, sidebarCollapsed.value ? 'collapsed' : 'open');
  }

  function setDensity(next: DensityMode): void {
    density.value = next;
    document.documentElement.dataset.density = next;
    writeStorage(DENSITY_STORAGE_KEY, next);
  }

  // Store 初始化即同步 DOM（防止硬刷新后 store 重建与 documentElement 漂移）
  applyTheme();
  applyLocale();
  document.documentElement.dataset.density = density.value;

  return {
    theme,
    locale,
    sidebarCollapsed,
    density,
    antdTheme,
    setTheme,
    toggleTheme,
    setLocale,
    toggleSidebar,
    setDensity,
  };
});
