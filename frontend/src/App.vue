<script setup lang="ts">
/**
 * 根组件（设计 §2.2）：主题提供者（AntD ConfigProvider + tokens.css 双层）+
 * 路由出口。全局 SSE 重连横幅挂载点随 T04 接线。
 */

import { computed, watchEffect } from 'vue';
import { ConfigProvider } from 'ant-design-vue';
import MfSprite from '@/components/MfSprite.vue';
import { resolveAntdLocale } from '@/i18n';
import { useUiStore } from '@/stores/ui';
import { useI18n } from 'vue-i18n';

const { t } = useI18n();
const ui = useUiStore();

/** AntD 组件语言包随应用语言联动（§8.7）。 */
const antdLocale = computed(() => resolveAntdLocale(ui.locale));

// 文档标题随语言切换（静态 HTML 中不硬编码用户可见文案）
watchEffect(() => {
  document.title = t('common.pageTitle');
});
</script>

<template>
  <ConfigProvider :theme="ui.antdTheme" :locale="antdLocale">
    <MfSprite />
    <router-view />
  </ConfigProvider>
</template>
