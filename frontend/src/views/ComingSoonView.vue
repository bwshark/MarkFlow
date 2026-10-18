<script setup lang="ts">
/** 未实现模块占位（沿用壳层空态；模块名取路由参数）。 */

import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useI18n } from 'vue-i18n';

const { t } = useI18n();
const route = useRoute();

const moduleLabel = computed<string>(() => {
  const id = String(route.params.module ?? '');
  const key = `nav.items.${id}`;
  const label = t(key);
  return label === key ? id : label;
});
</script>

<template>
  <div class="page">
    <section class="panel">
      <div class="empty">
        <div class="empty__title">{{ t('comingSoon.title') }}</div>
        <p class="empty__desc">{{ t('comingSoon.desc', { module: moduleLabel }) }}</p>
      </div>
    </section>
  </div>
</template>
