<script setup lang="ts">
/**
 * SVG sprite 注入（原型 shell.js 的纯字符串注入方案在 Vue 侧的等价实现）。
 * 内容为本地常量（assets/icons.ts），无外部输入，v-html 安全。
 */
import { SPRITE_SVG } from '@/assets/icons';
</script>

<template>
  <div style="position: absolute; width: 0; height: 0; overflow: hidden" aria-hidden="true" v-html="SPRITE_SVG" />
</template>
