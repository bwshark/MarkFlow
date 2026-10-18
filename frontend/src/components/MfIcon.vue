<script setup lang="ts">
/**
 * MarkFlow 图标（引用 assets/icons.ts 注入的 SVG sprite）。
 * 用法：<MfIcon name="i-grid" cls="nav-ico" />；尺寸用 cls 传 ico--12/14/20。
 */
defineProps<{
  name: string;
  cls?: string;
}>();
</script>

<template>
  <svg class="ico" :class="cls" aria-hidden="true"><use :href="`#${name}`" /></svg>
</template>
