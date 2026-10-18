<script setup lang="ts">
/**
 * 应用壳层（视觉基准：prototype/index.html 侧边导航 + 顶栏，结构逻辑对应原型 shell.js）。
 *
 * T01 范围：侧栏分组导航 / 项目切换 / GPU 卡 / SSE 指示 / 用户行 + 顶栏面包屑 /
 * SSE pill / 训练 chip / 主题切换 / 中英切换 / 通知 / 头像。
 * GPU 卡与 SSE 行的数值为原型演示值，T04 起接模型池快照轮询与 SSE 实连接。
 * 「审核台」徽标已接真实待审数（context store），其余徽标仍为演示值。
 */

import { computed, onMounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Segmented } from 'ant-design-vue';
import BrandMark from '@/components/BrandMark.vue';
import MfIcon from '@/components/MfIcon.vue';
import { reviewApi } from '@/api/annotations';
import { useUiStore } from '@/stores/ui';
import { useContextStore } from '@/stores/context';
import type { SupportedLocale } from '@/i18n';
import { useI18n } from 'vue-i18n';

interface NavItem {
  id: string;
  icon: string;
  /** 计数徽标（演示值） */
  count?: string;
  tone?: 'danger';
  /** 运行中徽标（演示值） */
  run?: string;
}

interface NavGroup {
  key: string;
  items: NavItem[];
}

const { t } = useI18n();
const ui = useUiStore();
const route = useRoute();
const router = useRouter();
const ctx = useContextStore();

/** 导航数据（原型 shell.js NAV 逐项对应，label 走 i18n key）。 */
const NAV_GROUPS: NavGroup[] = [
  { key: 'workspace', items: [{ id: 'cockpit', icon: 'i-grid' }] },
  { key: 'project', items: [{ id: 'projects', icon: 'i-project' }] },
  {
    key: 'data',
    items: [
      { id: 'dataset', icon: 'i-database' },
      { id: 'files', icon: 'i-folder' },
      { id: 'upload', icon: 'i-upload' },
      { id: 'lineage', icon: 'i-layers' },
    ],
  },
  {
    key: 'annotate',
    items: [
      { id: 'autoanno', icon: 'i-wand' },
      { id: 'annotate', icon: 'i-tag' },
      { id: 'video', icon: 'i-video' },
      { id: 'review', icon: 'i-review' },
    ],
  },
  {
    key: 'training',
    items: [
      { id: 'train', icon: 'i-train', run: '1' },
      { id: 'eval', icon: 'i-chart' },
      { id: 'models', icon: 'i-model' },
      { id: 'experiments', icon: 'i-flask' },
    ],
  },
  {
    key: 'quality',
    items: [
      { id: 'quality', icon: 'i-quality' },
      { id: 'golden', icon: 'i-golden' },
    ],
  },
  { key: 'flywheel', items: [{ id: 'flywheel', icon: 'i-flywheel', count: '314' }] },
  { key: 'pipeline', items: [{ id: 'pipeline', icon: 'i-pipeline' }] },
  {
    key: 'settings',
    items: [
      { id: 'users', icon: 'i-users' },
      { id: 'roles', icon: 'i-shield' },
      { id: 'settings', icon: 'i-settings' },
    ],
  },
];

/** 当前激活的导航项由路由驱动（meta.nav 或 coming-soon 的 module 参数）。 */
const activeId = computed<string>(() => {
  if (route.name === 'coming-soon' || route.name === 'app-fallback') {
    return String(route.params.module ?? 'projects');
  }
  return (route.meta.nav as string | undefined) ?? 'projects';
});

/** 导航项 → 目标路由（未实现模块走占位页）。 */
function resolveNavTarget(id: string): string {
  if (id === 'projects') {
    return '/app/projects';
  }
  if (id === 'dataset') {
    return ctx.projectId ? `/app/projects/${ctx.projectId}/datasets` : '/app/projects';
  }
  if (id === 'upload') {
    if (ctx.projectId && ctx.datasetId) {
      return `/app/projects/${ctx.projectId}/datasets/${ctx.datasetId}/upload`;
    }
    return ctx.projectId ? `/app/projects/${ctx.projectId}/datasets` : '/app/projects';
  }
  if (id === 'annotate') {
    if (ctx.projectId && ctx.datasetId) {
      return `/app/projects/${ctx.projectId}/datasets/${ctx.datasetId}/annotate`;
    }
    return ctx.projectId ? `/app/projects/${ctx.projectId}/datasets` : '/app/projects';
  }
  if (id === 'autoanno') {
    if (ctx.projectId && ctx.datasetId) {
      return `/app/projects/${ctx.projectId}/datasets/${ctx.datasetId}/auto`;
    }
    return ctx.projectId ? `/app/projects/${ctx.projectId}/datasets` : '/app/projects';
  }
  if (id === 'review') {
    return ctx.projectId ? `/app/projects/${ctx.projectId}/review` : '/app/projects';
  }
  return `/app/soon/${id}`;
}

function onNavClick(item: NavItem): void {
  void router.push(resolveNavTarget(item.id));
}

/** 导航徽标文案：「审核台」取真实待审数，其余沿用演示值。 */
function navCount(item: NavItem): string | undefined {
  if (item.id === 'review') {
    return ctx.pendingReview ? String(ctx.pendingReview) : undefined;
  }
  return item.count;
}

/** 徽标色调：待审数 > 0 时标红（积压需要被看见）。 */
function navTone(item: NavItem): 'danger' | undefined {
  if (item.id === 'review') {
    return ctx.pendingReview ? 'danger' : undefined;
  }
  return item.tone;
}

/** 拉取待审数（轻量：只要 total，page_size=1）。失败静默，不打断主流程。 */
async function refreshPendingReview(): Promise<void> {
  const projectId = ctx.projectId;
  if (!projectId) {
    ctx.setPendingReview(null);
    return;
  }
  try {
    const page = await reviewApi.queue(projectId, { page: 1, page_size: 1 });
    if (ctx.projectId === projectId) ctx.setPendingReview(page.total);
  } catch {
    ctx.setPendingReview(null);
  }
}

onMounted(refreshPendingReview);

watch(
  () => ctx.projectId,
  () => {
    void refreshPendingReview();
  },
);

// 标注工作台提交审核后回到列表页，徽标需跟着变（审核台内部自行维护，跳过以免双请求）
watch(
  () => route.path,
  (path) => {
    if (!path.includes('/review')) void refreshPendingReview();
  },
);

function goProjects(): void {
  void router.push('/app/projects');
}

const activeGroupKey = computed<string>(() => {
  for (const group of NAV_GROUPS) {
    if (group.items.some((item) => item.id === activeId.value)) {
      return group.key;
    }
  }
  return 'workspace';
});

const langOptions = computed(() => [
  { label: t('common.langZh'), value: 'zh-CN' },
  { label: t('common.langEn'), value: 'en-US' },
]);

const themeIcon = computed(() => (ui.theme === 'dark' ? 'i-sun' : 'i-moon'));

function onLocaleChange(value: string | number): void {
  if (value === 'zh-CN' || value === 'en-US') {
    ui.setLocale(value as SupportedLocale);
  }
}
</script>

<template>
  <div class="app" :class="{ 'is-collapsed': ui.sidebarCollapsed }">
    <!-- ============ 侧边导航 ============ -->
    <aside class="sidebar">
      <div class="sidebar__brand">
        <button
          class="brand-mark focus-ring"
          type="button"
          :title="t('shell.brandTitle')"
          :aria-label="t('shell.brandTitle')"
          @click="goProjects"
        >
          <BrandMark />
        </button>
        <div class="brand-copy">
          <b>{{ t('common.appName') }}</b>
          <span>{{ t('common.appTagline') }}</span>
        </div>
        <button
          class="icon-btn icon-btn--sm sidebar-collapse focus-ring"
          type="button"
          :title="ui.sidebarCollapsed ? t('shell.expand') : t('shell.collapse')"
          :aria-label="ui.sidebarCollapsed ? t('shell.expand') : t('shell.collapse')"
          @click="ui.toggleSidebar()"
        >
          <MfIcon name="i-collapse" />
        </button>
      </div>

      <button class="proj-switch focus-ring" type="button" @click="goProjects">
        <span class="proj-name">{{ t('shell.projectName') }}</span>
        <span class="type-badge type-badge--detection">{{ t('shell.taskType') }}</span>
        <MfIcon name="i-chevron-down" cls="proj-caret" />
        <span class="proj-meta num">{{ t('shell.projectMeta') }}</span>
      </button>

      <nav class="nav-scroll" :aria-label="t('shell.mainNav')">
        <div v-for="group in NAV_GROUPS" :key="group.key" class="nav-group">
          <div class="nav-group__title">{{ t(`nav.groups.${group.key}`) }}</div>
          <button
            v-for="item in group.items"
            :key="item.id"
            class="nav-item"
            :class="{ 'is-active': item.id === activeId }"
            type="button"
            :title="t(`nav.items.${item.id}`)"
            @click="onNavClick(item)"
          >
            <MfIcon :name="item.icon" cls="nav-ico" />
            <span class="nav-label">{{ t(`nav.items.${item.id}`) }}</span>
            <span
              v-if="navCount(item)"
              class="nav-chip"
              :class="navTone(item) ? `nav-chip--${navTone(item)}` : undefined"
            >
              {{ navCount(item) }}
            </span>
            <span v-else-if="item.run" class="nav-chip nav-chip--run">
              <i class="dot dot--running" />{{ item.run }}
            </span>
          </button>
        </div>
      </nav>

      <div class="sidebar__foot">
        <div class="gpu-card" :title="t('shell.gpuTitle', { name: t('shell.gpuName'), usage: t('shell.gpuUsage') })">
          <div class="gpu-row">
            <span class="gpu-name">{{ t('shell.gpuName') }}</span>
            <span class="gpu-num num">{{ t('shell.gpuUsage') }}</span>
          </div>
          <div class="gpu-bar"><i style="width: 76.6%" /></div>
        </div>
        <div class="sse-line">
          <i class="dot dot--success" />
          <span>{{ t('shell.sseConnected') }}</span>
          <span class="num sse-lat">{{ t('shell.sseTime') }}</span>
        </div>
        <div class="user-row">
          <span class="avatar avatar--32" :title="t('shell.userName')">LQ</span>
          <span class="user-copy">
            <b>{{ t('shell.userName') }}</b>
            <span>{{ t('shell.userRoles') }}</span>
          </span>
          <MfIcon name="i-chevron-down" cls="user-caret" />
        </div>
      </div>
    </aside>

    <!-- ============ 主区 ============ -->
    <div class="main">
      <header class="topbar">
        <div class="crumbs">
          <span class="crumb-root">{{ t('shell.projectName') }}</span>
          <span class="crumb-sep">/</span>
          <span>{{ t(`nav.groups.${activeGroupKey}`) }}</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-cur">{{ t(`shell.crumbs.${activeId}`) }}</span>
          <span class="crumbs-divider" />
          <span class="ctx-chip">
            <MfIcon name="i-database" cls="ico--14" />{{ t('shell.ctxChip') }}
          </span>
        </div>

        <div class="topbar-right">
          <span class="sse-pill"><i class="dot dot--success" />{{ t('shell.ssePill') }}</span>
          <span class="train-chip" :title="t('shell.trainChipTitle')">
            <svg class="ring ring--18" viewBox="0 0 40 40" aria-hidden="true">
              <circle cx="20" cy="20" r="16" class="ring-bg" />
              <circle cx="20" cy="20" r="16" class="ring-fg" stroke-dasharray="100.5" stroke-dashoffset="35.7" />
            </svg>
            <span class="train-chip__name">{{ t('shell.trainChipName') }}</span>
            <span class="train-chip__meta num">{{ t('shell.trainChipMeta') }}</span>
          </span>
          <button
            class="icon-btn focus-ring"
            type="button"
            :title="t('common.themeToggle')"
            :aria-label="t('common.themeToggle')"
            @click="ui.toggleTheme()"
          >
            <MfIcon :name="themeIcon" />
          </button>
          <Segmented :value="ui.locale" :options="langOptions" size="small" @change="onLocaleChange" />
          <button
            class="icon-btn icon-btn--bell focus-ring"
            type="button"
            :title="t('shell.bellTitle')"
            :aria-label="t('shell.bellTitle')"
          >
            <MfIcon name="i-bell" /><i class="bell-dot" />
          </button>
          <span class="avatar avatar--24" :title="t('shell.userName')">LQ</span>
        </div>
      </header>

      <!-- 内容区：业务子路由（未实现模块渲染 ComingSoonView 占位） -->
      <main class="content">
        <router-view />
      </main>
    </div>
  </div>
</template>
