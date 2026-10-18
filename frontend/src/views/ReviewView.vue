<script setup lang="ts">
/**
 * 审核台（规格 F-P0-11 审核流转 / F-P0-14 可追溯；视觉基准 prototype/review.html）。
 *
 * 定位：审核员在「提交版 vs 上一版」的差异视图上做出通过/驳回判定，判定理由写回留痕。
 *  - 画布只读：库内 `readonly` 模式，保留选中/缩放/平移，屏蔽拖拽与新建；
 *    需改标注时跳转标注工作台（审核结论与修改动作分离，权责清晰）。
 *  - 差异编码（与来源色相、置信度线型互不占用同一维度）：
 *      新增 = 成功色实线 · 删除 = 危险色长虚线 · 修改 = 警告色点线 · 未变 = 中性细虚线
 *  - 三视图：差异叠加 / 提交版 / 上一版；提交版与上一版回到「来源用色相 + 置信度用线型」。
 */

import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Button, Input, Select, Tooltip, message } from 'ant-design-vue';
import { useI18n } from 'vue-i18n';
import ImageTag from 'sciherd-image-tag';

import { ApiError } from '@/api/client';
import {
  annotationApi,
  imageApi,
  reviewApi,
  type AnnotationBundle,
  type DiffOut,
  type ImageStatus,
  type ShapeType,
} from '@/api/annotations';
import { categoryApi, type Category } from '@/api/categories';
import { projectApi } from '@/api/projects';
import { useContextStore } from '@/stores/context';
import { useUiStore } from '@/stores/ui';
import { buildDiffSides, describeCategoryChange, type DiffEntry, type DiffKind } from '@/utils/annotation-diff';
import { confidenceStyle, coorFromBox, coorFromPolygon, hexToRgba } from '@/utils/annotate-geometry';

type ViewMode = 'diff' | 'after' | 'before';
type Verdict = 'pass' | 'reject';

/** 画布形状（库 Shape 实例 + 业务字段）。 */
interface ReviewShape {
  uuid: string;
  type: number;
  coor: number[][];
  label?: string;
  strokeStyle?: string;
  fillStyle?: string;
  lineWidth?: number;
  lineDash?: number[];
  hatch?: { gap?: number; color?: string; lineWidth?: number };
  hide?: boolean;
  labelFillStyle?: string;
  textFillStyle?: string;
  labelFont?: string;
  labelMaxLen?: number;
  labelUp?: boolean;
  hideLabel?: boolean;
  diffKind: DiffKind;
  refId: number;
  categoryId: number;
  confidence: number | null;
  source: string;
  shapeType: ShapeType;
}

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const ctx = useContextStore();
const ui = useUiStore();

const projectId = computed<number>(() => Number(route.params.projectId));

/** 后端 page_size 上限 100。 */
const PAGE_SIZE = 100;

const queue = ref<
  Array<{
    image_id: number;
    filename: string;
    dataset_id: number;
    dataset_name: string;
    annotation_count: number;
    annotation_version: number;
    updated_at: string;
  }>
>([]);
const totalPending = ref(0);
const queuePage = ref(1);
const loadingQueue = ref(false);
const loadingImage = ref(false);
const activeImageId = ref<number | null>(null);
const bundle = ref<AnnotationBundle | null>(null);
const diff = ref<DiffOut | null>(null);
const diffMissing = ref(false);
const categories = ref<Category[]>([]);
const projectName = ref('');
const shapes = ref<ReviewShape[]>([]);
const activeUuid = ref<string | null>(null);
const activeRefId = ref<number | null>(null);

const viewMode = ref<ViewMode>('diff');
const onlyDiff = ref(true);
const showLabels = ref(false);
const verdict = ref<Verdict>('pass');
const rejectReason = ref<string | undefined>(undefined);
const note = ref('');
const submitting = ref(false);
const session = reactive({ passed: 0, rejected: 0 });

const canvasHost = ref<HTMLDivElement | null>(null);
let tag: ImageTag | null = null;
let objectUrl: string | null = null;

const viewOptions = computed(() => [
  { label: t('review.view.diff'), value: 'diff' },
  { label: t('review.view.after'), value: 'after' },
  { label: t('review.view.before'), value: 'before' },
]);

const reasonOptions = computed(() =>
  ['offset', 'category', 'miss', 'extra', 'mask', 'other'].map((key) => ({
    label: t(`review.reasons.${key}`),
    value: t(`review.reasons.${key}`),
  })),
);

const labelTextColor = computed(() => (ui.theme === 'dark' ? '#0B0D10' : '#FFFFFF'));

function cssVar(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

const sides = computed(() =>
  buildDiffSides(
    bundle.value?.annotations ?? [],
    diff.value?.added ?? [],
    diff.value?.removed ?? [],
    diff.value?.modified ?? [],
  ),
);

/** 当前视图要渲染的标注集合。 */
const entries = computed<DiffEntry[]>(() => {
  if (viewMode.value === 'after') return sides.value.after;
  if (viewMode.value === 'before') return sides.value.before;
  // 差异叠加：提交版全集 + 上一版中已删除的
  return [
    ...sides.value.after,
    ...sides.value.before.filter((item) => item.kind === 'removed'),
  ];
});

/** 差异账本（变更明细，按 新增 → 删除 → 修改 排序）。 */
interface LedgerRow {
  refId: number;
  kind: DiffKind;
  category: string;
  note: string | null;
  confidence: number | null;
  source: string;
}

const ledger = computed<LedgerRow[]>(() => {
  const rows: LedgerRow[] = [];
  const modifiedBefore = new Map<number, number>();
  for (const item of diff.value?.modified ?? []) {
    const before = item.before as { category_id?: number } | undefined;
    if (before?.category_id != null) modifiedBefore.set(Number(item.id), before.category_id);
  }
  for (const entry of sides.value.after) {
    if (entry.kind !== 'added' && entry.kind !== 'modified') continue;
    rows.push({
      refId: entry.refId,
      kind: entry.kind,
      category: categoryName(entry.categoryId),
      note:
        entry.kind === 'modified'
          ? describeCategoryChange(modifiedBefore.get(entry.refId), entry.categoryId, categoryName)
          : null,
      confidence: entry.confidence,
      source: entry.source,
    });
  }
  for (const entry of sides.value.before) {
    if (entry.kind !== 'removed') continue;
    rows.push({
      refId: entry.refId,
      kind: 'removed',
      category: categoryName(entry.categoryId),
      note: null,
      confidence: entry.confidence,
      source: entry.source,
    });
  }
  return rows;
});

const historyRows = computed(() => [...(bundle.value?.history ?? [])].reverse());

const progressTotal = computed(() => session.passed + session.rejected);
const progressPercent = computed(() => {
  const denominator = progressTotal.value + Math.max(0, totalPending.value - 0);
  if (!denominator) return 0;
  return Math.min(100, Math.round((progressTotal.value / denominator) * 100));
});

function categoryName(categoryId: number | undefined): string {
  if (categoryId == null) return '—';
  return categories.value.find((item) => item.id === categoryId)?.name ?? `#${categoryId}`;
}

/** 来源 → provenance 色相（与标注工作台同一套 6 色固定映射）。 */
function sourceColor(source: string | undefined): string {
  switch (source) {
    case 'vlm_rex':
    case 'vlm_locate':
      return cssVar('--prov-vlm-rex', '#FF9147');
    case 'sam21':
    case 'sam3':
      return cssVar('--prov-sam21', '#A3E635');
    case 'al_recommend':
      return cssVar('--prov-al-recommend', '#F46FB0');
    case 'import':
      return cssVar('--prov-import', '#8C93A8');
    case 'track':
      return cssVar('--prov-track', '#2DD4BF');
    default:
      return cssVar('--prov-manual', '#E9ECF1');
  }
}

/** 差异语义色 + 形状双编码（不单靠颜色）。 */
function diffColor(kind: DiffKind): string {
  if (kind === 'added') return cssVar('--success', '#34D399');
  if (kind === 'removed') return cssVar('--danger', '#F87171');
  if (kind === 'modified') return cssVar('--warning', '#FBBF24');
  return cssVar('--text-muted', '#6B7280');
}

function diffDash(kind: DiffKind): number[] | undefined {
  if (kind === 'removed') return [7, 4];
  if (kind === 'modified') return [3, 3];
  if (kind === 'same') return [2, 5];
  return undefined;
}

function diffSign(kind: DiffKind): string {
  if (kind === 'added') return '+';
  if (kind === 'removed') return '−';
  if (kind === 'modified') return '~';
  return '';
}

/** 差异项标签：`+ cattle 0.94` / `− trough 0.32`。 */
function entryLabel(entry: DiffEntry): string {
  const name = categoryName(entry.categoryId);
  const conf = entry.confidence == null ? '' : ` ${entry.confidence.toFixed(2)}`;
  if (viewMode.value !== 'diff') return `${name}${conf}`;
  const sign = diffSign(entry.kind);
  return sign ? `${sign} ${name}${conf}` : `${name}${conf}`;
}

function toShape(entry: DiffEntry, image: { width: number; height: number }): ReviewShape {
  const width = image.width || 1;
  const height = image.height || 1;
  const isPolygon = entry.shapeType === 'polygon' || entry.shapeType === 'mask';
  const shape: ReviewShape = {
    uuid: `d-${entry.kind}-${entry.refId}`,
    type: isPolygon ? 2 : 1,
    coor: [],
    diffKind: entry.kind,
    refId: entry.refId,
    categoryId: entry.categoryId,
    confidence: entry.confidence,
    source: entry.source,
    shapeType: entry.shapeType,
    hide: viewMode.value === 'diff' && onlyDiff.value && entry.kind === 'same',
  };
  shape.coor = isPolygon
    ? coorFromPolygon(entry.geometry as Array<[number, number]>, width, height)
    : coorFromBox(entry.geometry as [number, number, number, number], width, height);
  applyStyle(shape);
  return shape;
}

function applyStyle(shape: ReviewShape): void {
  if (viewMode.value === 'diff') {
    const color = diffColor(shape.diffKind);
    shape.strokeStyle = color;
    shape.fillStyle = shape.diffKind === 'same' ? 'transparent' : hexToRgba(color, 0.1);
    shape.lineDash = diffDash(shape.diffKind);
    shape.hatch = undefined;
    shape.lineWidth = shape.diffKind === 'same' ? 1 : 2;
  } else {
    const color = sourceColor(shape.source);
    const style = confidenceStyle(shape.confidence, color);
    shape.strokeStyle = color;
    shape.fillStyle = hexToRgba(color, 0.12);
    shape.lineDash = style.lineDash;
    shape.hatch = style.hatch;
    shape.lineWidth = 2;
  }
  shape.labelFillStyle = shape.strokeStyle;
  shape.textFillStyle = labelTextColor.value;
  shape.labelFont = '11px ui-monospace, SFMono-Regular, Menlo, monospace';
  shape.labelMaxLen = 24;
  shape.labelUp = true;
  shape.label = entryLabel({
    refId: shape.refId,
    kind: shape.diffKind,
    categoryId: shape.categoryId,
    shapeType: shape.shapeType,
    geometry: [],
    confidence: shape.confidence,
    source: shape.source,
    hidden: false,
  });
  shape.hideLabel = !showLabels.value;
}

function syncShapes(): void {
  shapes.value = tag ? ([...tag.dataset] as unknown as ReviewShape[]) : [];
}

/* ------------------------------------------------------------------ */
/* 数据加载                                                            */
/* ------------------------------------------------------------------ */

async function loadMeta(): Promise<void> {
  if (!Number.isFinite(projectId.value)) return;
  ctx.setProject(projectId.value);
  try {
    const [project, cats] = await Promise.all([
      projectApi.get(projectId.value),
      categoryApi.list(projectId.value),
    ]);
    projectName.value = project.name;
    categories.value = cats;
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('review.loadFailed'));
  }
}

async function loadQueue(selectFirst = true): Promise<void> {
  loadingQueue.value = true;
  try {
    queuePage.value = 1;
    const page = await reviewApi.queue(projectId.value, { page: 1, page_size: PAGE_SIZE });
    queue.value = page.items;
    totalPending.value = page.total;
    ctx.setPendingReview(page.total);
    if (selectFirst && page.items.length) {
      await openImage(page.items[0].image_id);
    }
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('review.loadFailed'));
  } finally {
    loadingQueue.value = false;
  }
}

/** 队列分页（后端 page_size 上限 100，超出需翻页）。 */
async function loadMore(): Promise<void> {
  if (loadingQueue.value || queue.value.length >= totalPending.value) return;
  loadingQueue.value = true;
  try {
    queuePage.value += 1;
    const page = await reviewApi.queue(projectId.value, { page: queuePage.value, page_size: PAGE_SIZE });
    const known = new Set(queue.value.map((item) => item.image_id));
    queue.value = [...queue.value, ...page.items.filter((item) => !known.has(item.image_id))];
    totalPending.value = page.total;
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('review.loadFailed'));
  } finally {
    loadingQueue.value = false;
  }
}

async function openImage(id: number): Promise<void> {
  if (!tag || !Number.isFinite(id) || id <= 0) return;
  loadingImage.value = true;
  try {
    const [blob, payload, diffResult] = await Promise.all([
      imageApi.fileBlob(id),
      annotationApi.bundle(id),
      annotationApi.diff(id).catch(() => null),
    ]);
    revokeObjectUrl();
    objectUrl = URL.createObjectURL(blob);

    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.src = objectUrl;
    await img.decode();

    tag.resize();
    tag.setImage(img);

    bundle.value = payload;
    diff.value = diffResult;
    diffMissing.value = !diffResult || (diffResult.added.length === 0 && diffResult.removed.length === 0 && diffResult.modified.length === 0);
    activeImageId.value = id;
    activeUuid.value = null;
    activeRefId.value = null;
    verdict.value = 'pass';
    rejectReason.value = undefined;
    note.value = '';
    // 每张图默认回到「差异叠加」：审核首要动作是看差异，避免沿用上一张的视图漏判
    viewMode.value = 'diff';
    onlyDiff.value = true;

    await render();
    tag.fitZoom();
    updateQuery(id);
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('review.loadFailed'));
  } finally {
    loadingImage.value = false;
  }
}

/** 重新按当前视图模式绘制（setData 内部是 setTimeout，需等一拍）。 */
function render(): Promise<void> {
  return new Promise((resolve) => {
    if (!tag || !bundle.value) {
      resolve();
      return;
    }
    const image = bundle.value.image;
    // 视图切换时坐标基准不变，但类别/差异标记会变，故整表重建
    const list = viewMode.value === 'diff'
      ? entries.value
      : viewMode.value === 'after'
        ? sides.value.after
        : sides.value.before;
    tag.setData(list.map((entry) => toShape(entry, image)) as never);
    window.setTimeout(() => {
      syncShapes();
      resolve();
    }, 0);
  });
}

function updateQuery(id: number): void {
  if (Number(route.query.image) === id) return;
  void router.replace({ query: { ...route.query, image: String(id) } });
}

function revokeObjectUrl(): void {
  if (objectUrl) {
    URL.revokeObjectURL(objectUrl);
    objectUrl = null;
  }
}

/* ------------------------------------------------------------------ */
/* 审核动作                                                            */
/* ------------------------------------------------------------------ */

function queueIndex(): number {
  return queue.value.findIndex((item) => item.image_id === activeImageId.value);
}

function goRelative(delta: number): void {
  const index = queueIndex();
  if (index < 0) return;
  const next = queue.value[index + delta];
  if (next) void openImage(next.image_id);
}

/** 审核完成后从队列摘除并顺延到下一张（没有下一张则回退上一张）。 */
async function advanceAfterReview(): Promise<void> {
  const index = queueIndex();
  queue.value = queue.value.filter((item) => item.image_id !== activeImageId.value);
  totalPending.value = Math.max(0, totalPending.value - 1);
  ctx.setPendingReview(totalPending.value);
  const next = queue.value[Math.min(index, queue.value.length - 1)];
  if (next) {
    await openImage(next.image_id);
    return;
  }
  activeImageId.value = null;
  bundle.value = null;
  diff.value = null;
  shapes.value = [];
  if (tag) tag.setData([] as never);
}

async function confirmReview(): Promise<void> {
  const id = activeImageId.value;
  if (!id) return;
  const noteText = note.value.trim();
  let reason: string | undefined;
  if (verdict.value === 'reject') {
    if (!rejectReason.value && !noteText) {
      message.warning(t('review.reasonRequired'));
      return;
    }
    reason = noteText ? `${rejectReason.value ?? t('review.reasons.other')}：${noteText}` : rejectReason.value;
  } else if (noteText) {
    reason = noteText;
  }

  submitting.value = true;
  try {
    const result = await annotationApi.review(id, verdict.value, reason);
    if (verdict.value === 'pass') session.passed += 1;
    else session.rejected += 1;
    message.success(
      verdict.value === 'pass'
        ? t('review.passDone', { name: bundle.value?.image.filename ?? '' })
        : t('review.rejectDone', { name: bundle.value?.image.filename ?? '' }),
    );
    // 本地同步状态，避免下一次进入该图时残留 pending
    if (bundle.value) {
      bundle.value.image.annotation_status = result.annotation_status as ImageStatus;
    }
    await advanceAfterReview();
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('review.actionFailed'));
  } finally {
    submitting.value = false;
  }
}

function skipCurrent(): void {
  const index = queueIndex();
  const next = queue.value[index + 1] ?? queue.value[0];
  if (next && next.image_id !== activeImageId.value) void openImage(next.image_id);
}

function focusRow(row: LedgerRow): void {
  activeRefId.value = row.refId;
  const target = shapes.value.find((item) => item.refId === row.refId);
  if (target && tag) {
    activeUuid.value = target.uuid;
    tag.selectShape(target.uuid);
  }
}

function goAnnotate(): void {
  const row = queue.value.find((item) => item.image_id === activeImageId.value) ?? queue.value[0];
  const datasetId = row?.dataset_id ?? ctx.datasetId;
  if (!datasetId) {
    void router.push(`/app/projects/${projectId.value}/datasets`);
    return;
  }
  void router.push(
    `/app/projects/${projectId.value}/datasets/${datasetId}/annotate?image=${activeImageId.value ?? ''}`,
  );
}

/* ------------------------------------------------------------------ */
/* 画布                                                                */
/* ------------------------------------------------------------------ */

function bindEvents(instance: ImageTag): void {
  instance.on('select', (evt: { shape?: ReviewShape }) => {
    activeUuid.value = evt?.shape?.uuid ?? null;
    activeRefId.value = evt?.shape?.refId ?? null;
  });
  instance.on('warn', (payload: { message?: string }) => {
    if (payload?.message) message.warning(payload.message);
  });
}

function onKeydown(event: KeyboardEvent): void {
  const target = event.target as HTMLElement | null;
  if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
  if (event.ctrlKey || event.metaKey) return;

  switch (event.key.toLowerCase()) {
    case 'a':
      verdict.value = 'pass';
      void confirmReview();
      break;
    case 'r':
      verdict.value = 'reject';
      break;
    case 'arrowleft':
      goRelative(-1);
      break;
    case 'arrowright':
      goRelative(1);
      break;
    case '1':
      viewMode.value = 'diff';
      break;
    case '2':
      viewMode.value = 'after';
      break;
    case '3':
      viewMode.value = 'before';
      break;
    default:
      break;
  }
}

function onResize(): void {
  tag?.resize();
}

onMounted(async () => {
  await nextTick();
  if (canvasHost.value) {
    tag = new ImageTag(canvasHost.value as HTMLElement);
    // 审核台只读：保留选中/缩放/平移，屏蔽新建、拖拽与顶点编辑
    tag.readonly = true;
    bindEvents(tag);
    tag.isMagnifierVisible = false;
    tag.hideLabel = true;
    tag.hoverLabelEnable = true;
    tag.scrollZoom = true;
    tag.setBackgroundGrid(true, {
      gridType: 'dots',
      gridColor: 'rgba(148, 163, 184, 0.16)',
      gridSize: 22,
      dotSize: 1,
    });
  }
  await loadMeta();
  await loadQueue(true);
  const queryImage = Number(route.query.image);
  if (Number.isFinite(queryImage) && queryImage > 0 && queryImage !== activeImageId.value) {
    const hit = queue.value.find((item) => item.image_id === queryImage);
    if (hit) await openImage(queryImage);
  }
  window.addEventListener('keydown', onKeydown);
  window.addEventListener('resize', onResize);
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown);
  window.removeEventListener('resize', onResize);
  revokeObjectUrl();
  tag?.destroy();
  tag = null;
});

watch([viewMode, onlyDiff], async () => {
  await render();
});

watch(showLabels, () => {
  for (const shape of shapes.value) shape.hideLabel = !showLabels.value;
  tag?.update();
});

watch(
  () => ui.theme,
  async () => {
    await render();
  },
);

/** 队列项相对等待时长（先进先审，卡片上要能看出积压）。 */
function waitText(iso: string): string {
  const ts = new Date(iso).getTime();
  if (!Number.isFinite(ts)) return '—';
  const minutes = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (minutes < 60) return t('review.waitMinutes', { n: minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 24) return t('review.waitHours', { n: hours });
  return t('review.waitDays', { n: Math.round(hours / 24) });
}

function actionText(action: string): string {
  return t(`review.actions.${action}`) as string;
}

function kindText(kind: DiffKind): string {
  return t(`review.kinds.${kind}`) as string;
}
</script>

<template>
  <div class="rv">
    <!-- ============ 左：待审核队列 ============ -->
    <aside class="rv-queue">
      <div class="rv-queue__head">
        <div class="rv-queue__title">
          {{ t('review.queue') }}
          <span class="rv-chip">{{ totalPending }}</span>
        </div>
        <Tooltip :title="t('review.refresh')">
          <Button size="small" :loading="loadingQueue" @click="loadQueue(false)">↻</Button>
        </Tooltip>
      </div>
      <div class="rv-queue__list">
        <button
          v-for="item in queue"
          :key="item.image_id"
          type="button"
          class="rv-item"
          :class="{ 'is-active': item.image_id === activeImageId }"
          @click="openImage(item.image_id)"
        >
          <span class="rv-item__name" :title="item.filename">{{ item.filename }}</span>
          <span class="rv-item__meta mono">
            <span class="rv-item__ds">{{ item.dataset_name }}</span>
            <span>{{ item.annotation_count }} · v{{ item.annotation_version }}</span>
          </span>
          <span class="rv-item__wait mono">{{ waitText(item.updated_at) }}</span>
        </button>
        <div v-if="!queue.length && !loadingQueue" class="rv-empty">
          <div class="rv-empty__title">{{ t('review.queueEmpty') }}</div>
          <div class="rv-empty__desc">{{ t('review.queueEmptyDesc') }}</div>
        </div>
        <button
          v-if="queue.length && queue.length < totalPending"
          type="button"
          class="rv-more"
          :disabled="loadingQueue"
          @click="loadMore"
        >
          {{ t('review.loadMore', { n: totalPending - queue.length }) }}
        </button>
      </div>
      <div class="rv-queue__foot mono">
        <span>{{ t('review.progressPassed') }} {{ session.passed }}</span>
        <span>{{ t('review.progressRejected') }} {{ session.rejected }}</span>
      </div>
    </aside>

    <!-- ============ 中：差异视图 ============ -->
    <section class="rv-main">
      <header class="rv-bar">
        <div class="rv-bar__crumbs">
          <button class="link" type="button" @click="router.push('/app/projects')">
            {{ projectName || t('review.projects') }}
          </button>
          <span>/</span>
          <span class="rv-bar__here">{{ t('review.title') }}</span>
          <span v-if="bundle" class="rv-bar__file mono">/ {{ bundle.image.filename }}</span>
        </div>
        <div v-if="bundle" class="rv-bar__meta">
          <span class="badge" :class="`badge--${bundle.image.annotation_status}`">
            {{ t(`annotate.status.${bundle.image.annotation_status}`) }}
          </span>
          <span class="mono text-tertiary">v{{ bundle.image.annotation_version }}</span>
          <span class="mono text-tertiary">{{ bundle.image.width }}×{{ bundle.image.height }}</span>
        </div>
      </header>

      <div class="rv-tools">
        <div class="rv-tools__group">
          <span class="rv-label">{{ t('review.viewLabel') }}</span>
          <Select
            v-model:value="viewMode"
            size="small"
            :options="viewOptions"
            style="width: 116px"
          />
        </div>
        <div class="rv-tools__group">
          <Button
            v-if="viewMode === 'diff'"
            size="small"
            :type="onlyDiff ? 'primary' : 'default'"
            @click="onlyDiff = !onlyDiff"
          >
            {{ t('review.onlyDiff') }}
          </Button>
          <Button size="small" :type="showLabels ? 'primary' : 'default'" @click="showLabels = !showLabels">
            {{ t('review.labels') }}
          </Button>
        </div>
        <div class="rv-tools__group rv-tools__group--right">
          <span class="rv-diffstat" v-if="viewMode === 'diff'">
            <em class="is-add">+{{ sides.counts.added }}</em>
            <em class="is-del">−{{ sides.counts.removed }}</em>
            <em class="is-mod">~{{ sides.counts.modified }}</em>
          </span>
          <Button size="small" :disabled="!bundle" @click="goAnnotate">{{ t('review.goAnnotate') }}</Button>
        </div>
      </div>

      <div class="rv-stage">
        <div ref="canvasHost" class="rv-canvas" />
        <div v-if="!bundle" class="rv-placeholder">
          <div>{{ loadingImage ? t('review.loading') : t('review.noSelection') }}</div>
        </div>
        <div v-if="loadingImage" class="rv-loading">{{ t('review.loading') }}</div>
        <div v-if="bundle && diffMissing && viewMode === 'diff'" class="rv-notice">
          {{ t('review.diffEmpty') }}
        </div>
      </div>

      <footer class="rv-status">
        <span class="mono">{{ t('review.shapeCount', { n: shapes.length }) }}</span>
        <span class="rv-status__sep" />
        <span class="mono rv-keyhint">{{ t('review.keyHint') }}</span>
        <span class="rv-status__spacer" />
        <button class="link" type="button" @click="goRelative(-1)">← {{ t('review.prev') }}</button>
        <button class="link" type="button" @click="goRelative(1)">{{ t('review.next') }} →</button>
      </footer>
    </section>

    <!-- ============ 右：审核操作 + 差异账本 + 时间轴 ============ -->
    <aside class="rv-panel">
      <section class="rv-section">
        <h3 class="rv-section__title">
          {{ t('review.verdict') }}
          <em v-if="queue.length" class="mono">{{ queueIndex() + 1 }} / {{ queue.length }}</em>
        </h3>
        <div class="rv-verdicts">
          <button
            type="button"
            class="rv-verdict"
            :class="{ 'is-on': verdict === 'pass' }"
            @click="verdict = 'pass'"
          >
            <span class="rv-verdict__dot" />
            <span>{{ t('review.approve') }}</span>
            <em class="mono">{{ t('review.approveHint') }}</em>
          </button>
          <button
            type="button"
            class="rv-verdict rv-verdict--reject"
            :class="{ 'is-on': verdict === 'reject' }"
            @click="verdict = 'reject'"
          >
            <span class="rv-verdict__dot" />
            <span>{{ t('review.reject') }}</span>
            <em class="mono">{{ t('review.rejectHint') }}</em>
          </button>
        </div>

        <div v-if="verdict === 'reject'" class="rv-field">
          <span class="rv-field__label">{{ t('review.reason') }}</span>
          <Select
            v-model:value="rejectReason"
            size="small"
            allow-clear
            :options="reasonOptions"
            :placeholder="t('review.reasonPlaceholder')"
            style="width: 100%"
          />
        </div>

        <div class="rv-field">
          <span class="rv-field__label">{{ t('review.note') }}</span>
          <Input.TextArea
            v-model:value="note"
            :rows="3"
            :placeholder="t('review.notePlaceholder')"
          />
          <span class="rv-field__hint">{{ t('review.noteHint') }}</span>
        </div>

        <div class="rv-actions">
          <Button type="primary" block :loading="submitting" :disabled="!bundle" @click="confirmReview">
            {{ t('review.confirm') }}
          </Button>
          <Button :disabled="!bundle" @click="skipCurrent">{{ t('review.skip') }}</Button>
        </div>
      </section>

      <section class="rv-section rv-section--grow">
        <h3 class="rv-section__title">
          {{ t('review.ledger') }}
          <em class="mono">{{ ledger.length }}</em>
        </h3>
        <div class="rv-ledger">
          <div
            v-for="row in ledger"
            :key="`${row.kind}-${row.refId}`"
            class="rv-row"
            :class="{ 'is-active': row.refId === activeRefId }"
            @click="focusRow(row)"
          >
            <span class="rv-tag" :class="`rv-tag--${row.kind}`">{{ kindText(row.kind) }}</span>
            <span class="rv-row__cat">
              {{ row.category }}
              <em v-if="row.note" class="rv-row__note">{{ row.note }}</em>
            </span>
            <span class="rv-row__conf mono">
              {{ row.confidence == null ? t('review.manual') : row.confidence.toFixed(2) }}
            </span>
            <i class="rv-row__prov" :style="{ background: sourceColor(row.source) }" :title="row.source" />
          </div>
          <div v-if="!ledger.length" class="rv-empty">
            {{ diffMissing ? t('review.ledgerEmpty') : t('review.ledgerHint') }}
          </div>
        </div>
      </section>

      <section class="rv-section">
        <h3 class="rv-section__title">
          {{ t('review.timeline') }}
          <em class="mono">{{ historyRows.length }}</em>
        </h3>
        <div class="rv-timeline">
          <div v-for="row in historyRows.slice(0, 5)" :key="row.id" class="rv-tl">
            <i class="rv-tl__dot" :class="`rv-tl__dot--${row.action}`" />
            <span class="rv-tl__action">{{ actionText(row.action) }}</span>
            <span class="mono rv-tl__ver">v{{ row.version }}</span>
            <span class="mono text-tertiary rv-tl__op">#{{ row.operator_id }}</span>
            <span v-if="row.reject_reason" class="rv-tl__reason" :title="row.reject_reason">
              {{ row.reject_reason }}
            </span>
          </div>
          <div v-if="!historyRows.length" class="rv-empty">{{ t('review.timelineEmpty') }}</div>
        </div>
      </section>

      <section class="rv-section">
        <h3 class="rv-section__title">{{ t('review.progress') }}</h3>
        <div class="rv-pbar"><i :style="{ width: `${progressPercent}%` }" /></div>
        <div class="rv-progress">
          <span>{{ t('review.progressPassed') }} <em class="mono is-add">{{ session.passed }}</em></span>
          <span>{{ t('review.progressRejected') }} <em class="mono is-del">{{ session.rejected }}</em></span>
          <span>{{ t('review.progressLeft') }} <em class="mono">{{ totalPending }}</em></span>
        </div>
        <div class="rv-field__hint rv-progress__hint">{{ t('review.progressHint') }}</div>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.rv {
  flex: 1;
  min-height: 0;
  display: flex;
  background: var(--bg-app);
}

/* ---------- 左：队列 ---------- */
.rv-queue {
  width: 236px;
  flex: none;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.rv-queue__head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--border-hairline);
}

.rv-queue__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
}

.rv-chip {
  padding: 0 6px;
  border-radius: 999px;
  background: var(--danger-subtle);
  border: 1px solid var(--danger-border);
  color: var(--danger-text);
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.rv-queue__list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 6px;
}

.rv-item {
  width: 100%;
  display: grid;
  grid-template-columns: 1fr auto;
  grid-template-areas:
    'name wait'
    'meta meta';
  gap: 2px 6px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  text-align: left;
}

.rv-item:hover {
  background: var(--bg-hover);
}

.rv-item.is-active {
  background: var(--accent-subtle);
  border-color: var(--accent-border);
  color: var(--text-primary);
}

.rv-item__name {
  grid-area: name;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rv-item__wait {
  grid-area: wait;
  font-size: 10px;
  color: var(--text-muted);
}

.rv-item__meta {
  grid-area: meta;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  color: var(--text-tertiary);
  min-width: 0;
}

.rv-item__ds {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 110px;
}

.rv-more {
  width: 100%;
  margin-top: 4px;
  padding: 5px 8px;
  border: 1px dashed var(--border-soft);
  border-radius: 6px;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 11px;
  cursor: pointer;
}

.rv-more:hover {
  background: var(--bg-hover);
  color: var(--text-secondary);
}

.rv-queue__foot {  flex: none;
  display: flex;
  justify-content: space-between;
  padding: 6px 10px;
  border-top: 1px solid var(--border-hairline);
  color: var(--text-tertiary);
  font-size: 11px;
}

/* ---------- 中：主区 ---------- */
.rv-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.rv-bar {
  height: 40px;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 12px;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.rv-bar__crumbs {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-tertiary);
  min-width: 0;
}

.rv-bar__here {
  color: var(--text-secondary);
}

.rv-bar__file {
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rv-bar__meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  flex: none;
}

.rv-tools {
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.rv-tools__group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.rv-tools__group--right {
  margin-left: auto;
}

.rv-label {
  font-size: 11px;
  color: var(--text-tertiary);
}

.rv-diffstat {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
}

.rv-diffstat em {
  font-style: normal;
}

.is-add {
  color: var(--success-text);
}

.is-del {
  color: var(--danger-text);
}

.is-mod {
  color: var(--warning-text);
}

.rv-stage {
  position: relative;
  flex: 1;
  min-height: 0;
  background: var(--bg-canvas);
}

.rv-canvas {
  position: absolute;
  inset: 0;
}

.rv-placeholder {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  color: var(--text-muted);
  font-size: 13px;
  pointer-events: none;
}

.rv-loading {
  position: absolute;
  top: 10px;
  left: 50%;
  transform: translateX(-50%);
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--bg-scrim);
  color: var(--text-secondary);
  font-size: 11px;
}

.rv-notice {
  position: absolute;
  left: 12px;
  bottom: 12px;
  padding: 4px 10px;
  border-radius: 6px;
  background: var(--bg-scrim);
  border: 1px solid var(--border-soft);
  color: var(--text-tertiary);
  font-size: 11px;
}

.rv-status {
  height: 28px;
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border-top: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-tertiary);
  font-size: 11px;
}

.rv-status__sep {
  width: 1px;
  height: 12px;
  background: var(--border-hairline);
}

.rv-status__spacer {
  flex: 1;
}

.rv-keyhint {
  color: var(--text-muted);
}

/* ---------- 右：审核操作 ---------- */
.rv-panel {
  width: 300px;
  flex: none;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  border-left: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.rv-section {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-hairline);
}

.rv-section--grow {
  flex: 1;
  min-height: 120px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.rv-section__title {
  margin: 0 0 8px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--text-tertiary);
  display: flex;
  align-items: center;
  gap: 6px;
}

.rv-section__title em {
  font-style: normal;
  color: var(--text-muted);
}

.rv-verdicts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

.rv-verdict {
  display: grid;
  grid-template-columns: 10px 1fr;
  align-items: center;
  gap: 4px 6px;
  padding: 6px 8px;
  border-radius: 6px;
  border: 1px solid var(--border-soft);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  text-align: left;
}

.rv-verdict em {
  grid-column: 2;
  font-style: normal;
  font-size: 10px;
  color: var(--text-muted);
}

.rv-verdict__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: 2px solid var(--border-strong);
}

.rv-verdict.is-on {
  border-color: var(--success-border);
  background: var(--success-subtle);
  color: var(--text-primary);
}

.rv-verdict.is-on .rv-verdict__dot {
  border-color: var(--success);
  background: var(--success);
}

.rv-verdict--reject.is-on {
  border-color: var(--danger-border);
  background: var(--danger-subtle);
}

.rv-verdict--reject.is-on .rv-verdict__dot {
  border-color: var(--danger);
  background: var(--danger);
}

.rv-field {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.rv-field__label {
  font-size: 11px;
  color: var(--text-tertiary);
}

.rv-field__hint {
  font-size: 10px;
  color: var(--text-muted);
}

.rv-actions {
  margin-top: 12px;
  display: flex;
  gap: 6px;
}

.rv-ledger {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.rv-row {
  display: grid;
  grid-template-columns: 40px 1fr 38px 8px;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border-radius: 5px;
  border: 1px solid transparent;
  cursor: pointer;
  font-size: 12px;
  color: var(--text-secondary);
}

.rv-row:hover {
  background: var(--bg-hover);
}

.rv-row.is-active {
  background: var(--accent-subtle);
  border-color: var(--accent-border);
  color: var(--text-primary);
}

.rv-tag {
  font-size: 10px;
  text-align: center;
  padding: 1px 0;
  border-radius: 3px;
  border: 1px solid var(--border-soft);
  color: var(--text-tertiary);
}

.rv-tag--added {
  color: var(--success-text);
  border-color: var(--success-border);
  background: var(--success-subtle);
}

.rv-tag--removed {
  color: var(--danger-text);
  border-color: var(--danger-border);
  background: var(--danger-subtle);
}

.rv-tag--modified {
  color: var(--warning-text);
  border-color: var(--warning-border);
  background: var(--warning-subtle);
}

.rv-row__cat {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rv-row__note {
  font-style: normal;
  font-size: 10px;
  color: var(--text-muted);
  margin-left: 4px;
}

.rv-row__conf {
  font-size: 10px;
  color: var(--text-tertiary);
  text-align: right;
}

.rv-row__prov {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  box-shadow: 0 0 0 1px var(--border-strong);
}

.rv-timeline {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.rv-tl {
  display: grid;
  grid-template-columns: 8px 1fr 28px 32px;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-secondary);
}

.rv-tl__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-muted);
}

.rv-tl__dot--submit {
  background: var(--info);
}

.rv-tl__dot--review_pass {
  background: var(--success);
}

.rv-tl__dot--review_reject {
  background: var(--danger);
}

.rv-tl__dot--modify {
  background: var(--accent);
}

.rv-tl__action {
  color: var(--text-secondary);
}

.rv-tl__ver,
.rv-tl__op {
  font-size: 10px;
  color: var(--text-tertiary);
}

.rv-tl__reason {
  grid-column: 2 / -1;
  font-size: 10px;
  color: var(--danger-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rv-pbar {
  height: 4px;
  border-radius: 999px;
  background: var(--bg-elevated);
  overflow: hidden;
}

.rv-pbar i {
  display: block;
  height: 100%;
  background: var(--accent);
  transition: width 0.2s ease;
}

.rv-progress {
  margin-top: 8px;
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--text-tertiary);
}

.rv-progress em {
  font-style: normal;
}

.rv-progress__hint {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--border-soft);
}

/* ---------- 通用 ---------- */
.badge {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  border: 1px solid var(--border-soft);
  color: var(--text-secondary);
}

.badge--approved {
  color: var(--success-text);
  border-color: var(--success-border);
  background: var(--success-subtle);
}

.badge--pending_review {
  color: var(--warning-text);
  border-color: var(--warning-border);
  background: var(--warning-subtle);
}

.badge--rejected {
  color: var(--danger-text);
  border-color: var(--danger-border);
  background: var(--danger-subtle);
}

.badge--auto_generated {
  color: var(--info-text);
  border-color: var(--info-border);
  background: var(--info-subtle);
}

.rv-empty {
  padding: 10px 2px;
  font-size: 11px;
  color: var(--text-muted);
}

.rv-empty__title {
  color: var(--text-secondary);
  margin-bottom: 4px;
}

.rv-empty__desc {
  font-size: 10px;
}

.link {
  border: none;
  background: transparent;
  color: var(--accent-text);
  cursor: pointer;
  font-size: 12px;
  padding: 0;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.text-tertiary {
  color: var(--text-tertiary);
}
</style>
