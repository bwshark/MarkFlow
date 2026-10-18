<script setup lang="ts">
/**
 * 标注工作台（规格 F-P0-05 / F-P0-14；视觉基准 prototype/annotate.html）。
 *
 * 画布引擎：自研 sciherd-image-tag（矩形 / 多边形 / 顶点编辑 / 单框隐藏）。
 * 视觉铁律（项目 MEMORY）：
 *  - 来源用色相：6 色 provenance 固定映射（manual / vlm / sam / import / track / recommend）
 *  - 置信度用线型：≥0.7 实线；0.4–0.7 虚线；<0.4 虚线 + 45° 斜纹（hatch 为本次增强）
 * 坐标：库内用原图像素，后端用归一化；此处双向换算。
 */

import { computed, h, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Button, Input, Modal, Select, Switch, Tooltip, message } from 'ant-design-vue';
import { useI18n } from 'vue-i18n';
import ImageTag from 'sciherd-image-tag';

import { ApiError } from '@/api/client';
import {
  annotationApi,
  autolabelApi,
  imageApi,
  type AnnotationBundle,
  type AnnotationIn,
  type ImageListItem,
  type ImageMeta,
  type ShapeType,
} from '@/api/annotations';
import { categoryApi, type Category } from '@/api/categories';
import { datasetApi } from '@/api/datasets';
import { projectApi } from '@/api/projects';
import { useContextStore } from '@/stores/context';
import { useUiStore } from '@/stores/ui';
import {
  boxFromCoor,
  confidenceStyle,
  coorFromBox,
  coorFromPolygon,
  hexToRgba,
  polygonFromCoor,
} from '@/utils/annotate-geometry';

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const ctx = useContextStore();
const ui = useUiStore();

const projectId = computed<number>(() => Number(route.params.projectId));
const datasetId = computed<number>(() => Number(route.params.datasetId));

/** 画布内的业务形状（库 Shape 实例 + 附加业务字段）。 */
interface WorkShape {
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
  annotationId?: number | null;
  categoryId?: number;
  confidence?: number | null;
  source?: string;
  shapeType?: ShapeType;
}

const canvasHost = ref<HTMLDivElement | null>(null);
const images = ref<ImageListItem[]>([]);
const total = ref(0);
const categories = ref<Category[]>([]);
const current = ref<AnnotationBundle | null>(null);
const shapes = ref<WorkShape[]>([]);
const imageId = ref<number | null>(null);
const activeUuid = ref<string | null>(null);
const activeCategoryId = ref<number | null>(null);
const datasetName = ref('');
const projectName = ref('');

const loadingImages = ref(false);
const loadingImage = ref(false);
const saving = ref(false);
const dirty = ref(false);
const autoSave = ref(true);
const keyword = ref('');
const statusFilter = ref<string | undefined>(undefined);
const createMode = ref(0);
const addVertexMode = ref(false);
const showLabels = ref(false);
const lastSavedAt = ref<string>('');

let tag: ImageTag | null = null;
let objectUrl: string | null = null;
let saveTimer: number | null = null;
let suppressDirtyUntil = 0;

const statusOptions = computed(() => [
  { label: t('annotate.statusAll'), value: undefined },
  { label: t('annotate.statusUnannotated'), value: 'unannotated' },
  { label: t('annotate.statusAuto'), value: 'auto_generated' },
  { label: t('annotate.statusPending'), value: 'pending_review' },
  { label: t('annotate.statusApproved'), value: 'approved' },
  { label: t('annotate.statusRejected'), value: 'rejected' },
]);

const currentImage = computed<ImageMeta | null>(() => current.value?.image ?? null);
const activeShape = computed<WorkShape | null>(
  () => shapes.value.find((item) => item.uuid === activeUuid.value) ?? null,
);
const dirtyLabel = computed(() => (dirty.value ? t('annotate.unsaved') : t('annotate.saved')));

/** 主题相关的标签文字色（标签底色是来源色，需保证对比度）。 */
const labelTextColor = computed(() => (ui.theme === 'dark' ? '#0B0D10' : '#FFFFFF'));

function cssVar(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

/** 来源 → provenance 色相（6 色固定映射）。 */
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

/** 后端标注 → 画布形状。 */
function toShape(annotation: AnnotationBundle['annotations'][number], image: ImageMeta): WorkShape {
  const width = image.width || 1;
  const height = image.height || 1;
  const color = sourceColor(annotation.source);
  const style = confidenceStyle(annotation.confidence, color);
  const shapeType: ShapeType = annotation.shape_type;
  const label =
    annotation.confidence == null
      ? annotation.category_name
      : `${annotation.category_name} ${annotation.confidence.toFixed(2)}`;
  const base: WorkShape = {
    uuid: `ann-${annotation.id}`,
    type: shapeType === 'box' || shapeType === 'track' ? 1 : 2,
    coor: [],
    label,
    strokeStyle: color,
    fillStyle: hexToRgba(color, 0.12),
    lineWidth: 2,
    labelFillStyle: color,
    textFillStyle: labelTextColor.value,
    labelFont: '11px ui-monospace, SFMono-Regular, Menlo, monospace',
    labelMaxLen: 24,
    labelUp: true,
    hideLabel: !showLabels.value,
    hide: annotation.hidden,
    annotationId: annotation.id,
    categoryId: annotation.category_id,
    confidence: annotation.confidence,
    source: annotation.source,
    shapeType,
    ...style,
  };
  base.coor =
    base.type === 2
      ? coorFromPolygon(annotation.geometry as Array<[number, number]>, width, height)
      : coorFromBox(annotation.geometry as [number, number, number, number], width, height);
  return base;
}

/** 画布形状 → 后端标注（越界/退化形状返回 null）。 */
function toPayload(shape: WorkShape, image: ImageMeta): AnnotationIn | null {
  if (!shape.categoryId) return null;
  const width = image.width || 1;
  const height = image.height || 1;
  const shapeType: ShapeType = shape.shapeType ?? (shape.type === 2 ? 'polygon' : 'box');
  const shared = {
    id: shape.annotationId ?? null,
    category_id: shape.categoryId,
    confidence: shape.confidence ?? null,
    hidden: Boolean(shape.hide),
  };

  if (shapeType === 'polygon' || shapeType === 'mask' || shape.type === 2) {
    const geometry = polygonFromCoor(shape.coor as Array<[number, number]>, width, height);
    if (!geometry) return null;
    return { ...shared, shape_type: shapeType, geometry };
  }

  const geometry = boxFromCoor(shape.coor as Array<[number, number]>, width, height);
  if (!geometry) return null;
  return { ...shared, shape_type: shapeType, geometry };
}

function categoryName(categoryId: number | undefined): string {
  if (!categoryId) return t('annotate.noCategory');
  return categories.value.find((item) => item.id === categoryId)?.name ?? `#${categoryId}`;
}

/** 把业务样式（来源色 / 置信度线型）写到形状上。 */
function applyStyle(shape: WorkShape): void {
  const color = sourceColor(shape.source);
  const style = confidenceStyle(shape.confidence, color);
  shape.strokeStyle = color;
  shape.fillStyle = hexToRgba(color, 0.12);
  shape.labelFillStyle = color;
  shape.textFillStyle = labelTextColor.value;
  shape.lineDash = style.lineDash;
  shape.hatch = style.hatch;
  shape.lineWidth = 2;
  shape.labelUp = true;
  shape.labelFont = '11px ui-monospace, SFMono-Regular, Menlo, monospace';
  shape.labelMaxLen = 24;
  shape.label = shape.confidence == null ? categoryName(shape.categoryId) : `${categoryName(shape.categoryId)} ${shape.confidence.toFixed(2)}`;
  shape.hideLabel = !showLabels.value;
}

function syncShapes(): void {
  shapes.value = tag ? ([...tag.dataset] as unknown as WorkShape[]) : [];
}

function statusDot(status: string): string {
  if (status === 'approved') return 'dot--success';
  if (status === 'pending_review') return 'dot--warning';
  if (status === 'rejected') return 'dot--danger';
  if (status === 'auto_generated') return 'dot--info';
  return 'dot--muted';
}

/* ------------------------------------------------------------------ */
/* 数据加载                                                            */
/* ------------------------------------------------------------------ */

async function loadMeta(): Promise<void> {
  if (!Number.isFinite(projectId.value) || !Number.isFinite(datasetId.value)) return;
  ctx.setProject(projectId.value);
  ctx.setDataset(datasetId.value);
  try {
    const [project, dataset, cats] = await Promise.all([
      projectApi.get(projectId.value),
      datasetApi.get(datasetId.value),
      categoryApi.list(projectId.value),
    ]);
    projectName.value = project.name;
    datasetName.value = dataset.name;
    categories.value = cats.filter((item) => item.enabled);
    if (activeCategoryId.value == null && categories.value.length) {
      activeCategoryId.value = categories.value[0].id;
    }
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.loadFailed'));
  }
}

async function loadImages(): Promise<void> {
  if (!Number.isFinite(datasetId.value)) return;
  loadingImages.value = true;
  try {
    const page = await imageApi.list(datasetId.value, {
      page: 1,
      page_size: 100,
      status: statusFilter.value,
      keyword: keyword.value.trim() || undefined,
    });
    images.value = page.items;
    total.value = page.total;
    if (!imageId.value && page.items.length) {
      await openImage(page.items[0].id);
    }
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.loadFailed'));
  } finally {
    loadingImages.value = false;
  }
}

async function openImage(id: number): Promise<void> {
  if (!tag) return;
  if (!Number.isFinite(id) || id <= 0) return;
  if (dirty.value) {
    const ok = await saveNow(true);
    if (!ok) return;
  }
  loadingImage.value = true;
  try {
    const [blob, bundle] = await Promise.all([imageApi.fileBlob(id), annotationApi.bundle(id)]);
    revokeObjectUrl();
    objectUrl = URL.createObjectURL(blob);

    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.src = objectUrl;
    await img.decode();

    tag.resize();
    tag.setImage(img);
    current.value = bundle;
    imageId.value = id;
    activeUuid.value = null;
    suppressDirtyUntil = Date.now() + 600;
    await applyShapes(bundle.annotations.map((item) => toShape(item, bundle.image)));
    tag.fitZoom();
    dirty.value = false;
    lastSavedAt.value = '';
    updateQuery(id);
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.loadFailed'));
  } finally {
    loadingImage.value = false;
  }
}

/** setData 内部是 setTimeout，需等一拍再同步 dataset。 */
function applyShapes(list: WorkShape[]): Promise<void> {
  return new Promise((resolve) => {
    if (!tag) {
      resolve();
      return;
    }
    tag.setData(list as never);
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
/* 保存 / 状态流转                                                     */
/* ------------------------------------------------------------------ */

function markDirty(): void {
  if (Date.now() < suppressDirtyUntil) return;
  if (!current.value) return;
  dirty.value = true;
  if (!autoSave.value) return;
  if (saveTimer) window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    void saveNow(true);
  }, 1500);
}

async function saveNow(silent = false): Promise<boolean> {
  if (!tag || !current.value) return false;
  if (saveTimer) {
    window.clearTimeout(saveTimer);
    saveTimer = null;
  }
  const image = current.value.image;
  const list = tag.dataset as unknown as WorkShape[];
  const beforeIds = new Set(current.value.annotations.map((item) => item.id));
  const payload: AnnotationIn[] = [];
  for (const shape of list) {
    const item = toPayload(shape, image);
    if (item) payload.push(item);
  }

  saving.value = true;
  try {
    const bundle = await annotationApi.save(image.id, payload);
    // 新增标注的 id 按提交顺序回填（后端新 id 递增且排在最后）
    const createdIds = bundle.annotations
      .map((item) => item.id)
      .filter((id) => !beforeIds.has(id))
      .sort((a, b) => a - b);
    let cursor = 0;
    for (const shape of list) {
      if (!shape.annotationId && cursor < createdIds.length) {
        shape.annotationId = createdIds[cursor];
        cursor += 1;
      }
    }
    current.value = bundle;
    dirty.value = false;
    lastSavedAt.value = new Date().toLocaleTimeString();
    patchListItem(bundle);
    if (!silent) message.success(t('annotate.saved'));
    return true;
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.saveFailed'));
    return false;
  } finally {
    saving.value = false;
  }
}

function patchListItem(bundle: AnnotationBundle): void {
  const target = images.value.find((item) => item.id === bundle.image.id);
  if (!target) return;
  target.annotation_status = bundle.image.annotation_status;
  target.annotation_version = bundle.image.annotation_version;
  target.annotation_count = bundle.annotations.length;
}

async function submitReview(): Promise<void> {
  if (!current.value) return;
  if (dirty.value) {
    const ok = await saveNow(true);
    if (!ok) return;
  }
  try {
    const result = await annotationApi.submit(current.value.image.id);
    current.value.image.annotation_status = result.annotation_status;
    current.value.image.annotation_version = result.annotation_version;
    patchListItem(current.value);
    message.success(t('annotate.submitted'));
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.actionFailed'));
  }
}

function reviewImage(action: 'pass' | 'reject'): void {
  if (!current.value) return;
  if (action === 'pass') {
    void doReview('pass');
    return;
  }
  let reason = '';
  Modal.confirm({
    title: t('annotate.rejectTitle'),
    content: () =>
      h('input', {
        class: 'anno-reason-input',
        placeholder: t('annotate.rejectPlaceholder'),
        onInput: (event: Event) => {
          reason = (event.target as HTMLInputElement).value;
        },
      }),
    okText: t('annotate.reject'),
    okType: 'danger',
    cancelText: t('annotate.cancel'),
    onOk: async () => {
      if (!reason.trim()) {
        message.warning(t('annotate.rejectReasonRequired'));
        return Promise.reject(new Error('reason required'));
      }
      await doReview('reject', reason.trim());
    },
  });
}

async function doReview(action: 'pass' | 'reject', reason?: string): Promise<void> {
  if (!current.value) return;
  try {
    const result = await annotationApi.review(current.value.image.id, action, reason);
    current.value.image.annotation_status = result.annotation_status;
    current.value.image.annotation_version = result.annotation_version;
    patchListItem(current.value);
    message.success(action === 'pass' ? t('annotate.approved') : t('annotate.rejected'));
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.actionFailed'));
  }
}

/* ------------------------------------------------------------------ */
/* 标注编辑                                                            */
/* ------------------------------------------------------------------ */

function setCreateMode(mode: number): void {
  createMode.value = mode;
  addVertexMode.value = false;
  tag?.setCreateMode(mode);
  if (tag) {
    tag.addVertex = false;
    tag.removeVertex = false;
  }
}

function toggleVertexMode(): void {
  addVertexMode.value = !addVertexMode.value;
  createMode.value = 0;
  if (tag) {
    tag.setCreateMode(0);
    tag.addVertex = addVertexMode.value;
    tag.removeVertex = false;
  }
}

function selectShape(shape: WorkShape): void {
  activeUuid.value = shape.uuid;
  tag?.selectShape(shape.uuid);
}

function toggleHide(shape: WorkShape): void {
  tag?.setShapeProps(shape.uuid, { hide: !shape.hide } as never);
  syncShapes();
  markDirty();
}

function removeShape(shape: WorkShape): void {
  tag?.deleteShape(shape.uuid);
  syncShapes();
  markDirty();
}

function assignCategory(categoryId: number): void {
  activeCategoryId.value = categoryId;
  const shape = activeShape.value;
  if (!shape || !tag) return;
  shape.categoryId = categoryId;
  shape.source = shape.source ?? 'manual';
  applyStyle(shape);
  tag.update();
  syncShapes();
  markDirty();
}

function toggleShowLabels(): void {
  showLabels.value = !showLabels.value;
  for (const shape of shapes.value) {
    shape.hideLabel = !showLabels.value;
  }
  tag?.update();
}

async function runNms(): Promise<void> {
  if (!current.value) return;
  if (dirty.value) {
    const ok = await saveNow(true);
    if (!ok) return;
  }
  try {
    const result = await annotationApi.nms(current.value.image.id, 0.5, true);
    message.success(t('annotate.nmsDone', { kept: result.kept, removed: result.removed }));
    await openImage(current.value.image.id);
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.actionFailed'));
  }
}

async function refineSelected(): Promise<void> {
  const shape = activeShape.value;
  if (!current.value || !shape) {
    message.warning(t('annotate.selectFirst'));
    return;
  }
  if (dirty.value) {
    const ok = await saveNow(true);
    if (!ok) return;
  }
  if (!shape.annotationId) {
    message.warning(t('annotate.saveFirst'));
    return;
  }
  try {
    const result = await autolabelApi.samMask(datasetId.value, {
      image_id: current.value.image.id,
      annotation_ids: [shape.annotationId],
    });
    message.success(t('annotate.samDone', { refined: result.refined }));
    await openImage(current.value.image.id);
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('annotate.actionFailed'));
  }
}

function runAuto(): void {
  Modal.confirm({
    title: t('annotate.autoTitle'),
    content: t('annotate.autoDesc'),
    okText: t('annotate.autoStart'),
    cancelText: t('annotate.cancel'),
    onOk: async () => {
      try {
        const result = await autolabelApi.auto(datasetId.value, { max_images: 50 });
        message.success(
          t('annotate.autoDone', { created: result.annotations_created, ms: result.elapsed_ms }),
        );
        await loadImages();
        if (current.value) await openImage(current.value.image.id);
      } catch (e) {
        message.error(e instanceof ApiError ? e.message : t('annotate.actionFailed'));
      }
    },
  });
}

/* ------------------------------------------------------------------ */
/* 画布实例                                                            */
/* ------------------------------------------------------------------ */

function bindEvents(instance: ImageTag): void {
  instance.on('select', (evt: { shape?: WorkShape }) => {
    activeUuid.value = evt?.shape?.uuid ?? null;
  });

  instance.on('add', (evt: { shape?: WorkShape }) => {
    const shape = evt?.shape;
    if (!shape) return;
    shape.annotationId = null;
    shape.source = 'manual';
    shape.confidence = null;
    shape.shapeType = shape.type === 2 ? 'polygon' : 'box';
    shape.categoryId = activeCategoryId.value ?? categories.value[0]?.id;
    if (!shape.categoryId) {
      instance.deleteShape(shape.uuid);
      message.warning(t('annotate.pickCategory'));
      return;
    }
    applyStyle(shape);
    activeUuid.value = shape.uuid;
    instance.update();
    syncShapes();
    markDirty();
  });

  instance.on('delete', () => {
    syncShapes();
    markDirty();
  });

  instance.on('updated', () => {
    syncShapes();
    markDirty();
  });

  instance.on('warn', (payload: { message?: string }) => {
    if (payload?.message) message.warning(payload.message);
  });
}

function onKeydown(event: KeyboardEvent): void {
  const target = event.target as HTMLElement | null;
  if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;

  const meta = event.ctrlKey || event.metaKey;
  if (meta && event.key.toLowerCase() === 's') {
    event.preventDefault();
    void saveNow();
    return;
  }
  if (meta) return;

  switch (event.key.toLowerCase()) {
    case 'v':
      setCreateMode(0);
      break;
    case 'r':
    case 'b':
      setCreateMode(1);
      break;
    case 'p':
      setCreateMode(2);
      break;
    case 'g':
      toggleVertexMode();
      break;
    case 'h':
      if (activeShape.value) toggleHide(activeShape.value);
      break;
    case 'l':
      toggleShowLabels();
      break;
    case 'arrowleft':
      goRelative(-1);
      break;
    case 'arrowright':
      goRelative(1);
      break;
    default:
      break;
  }
}

function goRelative(delta: number): void {
  if (!imageId.value) return;
  const index = images.value.findIndex((item) => item.id === imageId.value);
  const next = images.value[index + delta];
  if (next) void openImage(next.id);
}

function onResize(): void {
  tag?.resize();
}

onMounted(async () => {
  await nextTick();
  if (canvasHost.value) {
    tag = new ImageTag(canvasHost.value as HTMLElement);
    bindEvents(tag);
    tag.isMagnifierVisible = false;
    tag.hideLabel = true;
    tag.hoverLabelEnable = true;
    tag.scrollZoom = true;
    tag.MIN_WIDTH = 4;
    tag.MIN_HEIGHT = 4;
    // 图片外区域用低对比点阵，避免棋盘格抢走标注视觉
    tag.setBackgroundGrid(true, {
      gridType: 'dots',
      gridColor: 'rgba(148, 163, 184, 0.16)',
      gridSize: 22,
      dotSize: 1,
    });
  }
  await loadMeta();
  await loadImages();
  const queryImage = Number(route.query.image);
  if (Number.isFinite(queryImage) && queryImage > 0 && queryImage !== imageId.value) {
    await openImage(queryImage);
  }
  window.addEventListener('keydown', onKeydown);
  window.addEventListener('resize', onResize);
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown);
  window.removeEventListener('resize', onResize);
  if (saveTimer) window.clearTimeout(saveTimer);
  revokeObjectUrl();
  tag?.destroy();
  tag = null;
});

watch(
  () => ui.theme,
  () => {
    if (!tag) return;
    for (const shape of shapes.value) applyStyle(shape);
    tag.update();
  },
);
</script>

<template>
  <div class="anno">
    <aside class="anno-side">
      <div class="anno-side__head">
        <Input
          v-model:value="keyword"
          size="small"
          allow-clear
          :placeholder="t('annotate.search')"
          @press-enter="loadImages"
          @change="loadImages"
        />
        <Select
          v-model:value="statusFilter"
          size="small"
          :options="statusOptions"
          style="width: 100%"
          @change="loadImages"
        />
      </div>

      <div class="anno-side__list">
        <button
          v-for="item in images"
          :key="item.id"
          type="button"
          class="anno-thumb"
          :class="{ 'is-active': item.id === imageId }"
          @click="openImage(item.id)"
        >
          <span class="anno-thumb__idx mono">{{ item.id }}</span>
          <span class="anno-thumb__name" :title="item.filename">{{ item.filename }}</span>
          <span class="anno-thumb__meta">
            <i class="dot" :class="statusDot(item.annotation_status)" />
            <span class="mono">{{ item.annotation_count }}</span>
          </span>
        </button>
        <div v-if="!images.length && !loadingImages" class="anno-empty">
          {{ t('annotate.noImages') }}
        </div>
      </div>

      <div class="anno-side__foot mono">{{ images.length }} / {{ total }}</div>
    </aside>

    <section class="anno-main">
      <header class="anno-bar">
        <div class="anno-bar__crumbs">
          <button class="link" type="button" @click="router.push('/app/projects')">
            {{ projectName || t('annotate.projects') }}
          </button>
          <span>/</span>
          <button
            class="link"
            type="button"
            @click="router.push(`/app/projects/${projectId}/datasets`)"
          >
            {{ datasetName || t('annotate.dataset') }}
          </button>
          <span v-if="currentImage" class="anno-bar__file mono">/ {{ currentImage.filename }}</span>
        </div>
        <div class="anno-bar__meta" v-if="currentImage">
          <span class="badge" :class="`badge--${currentImage.annotation_status}`">
            {{ t(`annotate.status.${currentImage.annotation_status}`) }}
          </span>
          <span class="mono text-tertiary">v{{ currentImage.annotation_version }}</span>
          <span class="mono text-tertiary">{{ currentImage.width }}×{{ currentImage.height }}</span>
        </div>
      </header>

      <div class="anno-tools">
        <div class="anno-tools__group">
          <Tooltip :title="t('annotate.tipSelect')">
            <Button size="small" :type="createMode === 0 ? 'primary' : 'default'" @click="setCreateMode(0)">
              {{ t('annotate.select') }}
            </Button>
          </Tooltip>
          <Tooltip :title="t('annotate.tipBox')">
            <Button size="small" :type="createMode === 1 ? 'primary' : 'default'" @click="setCreateMode(1)">
              {{ t('annotate.box') }}
            </Button>
          </Tooltip>
          <Tooltip :title="t('annotate.tipPolygon')">
            <Button size="small" :type="createMode === 2 ? 'primary' : 'default'" @click="setCreateMode(2)">
              {{ t('annotate.polygon') }}
            </Button>
          </Tooltip>
          <Tooltip :title="t('annotate.tipVertex')">
            <Button size="small" :type="addVertexMode ? 'primary' : 'default'" @click="toggleVertexMode">
              {{ t('annotate.vertex') }}
            </Button>
          </Tooltip>
        </div>

        <div class="anno-tools__group">
          <Button size="small" :disabled="!activeShape" @click="activeShape && toggleHide(activeShape)">
            {{ t('annotate.hide') }}
          </Button>
          <Button size="small" danger :disabled="!activeShape" @click="activeShape && removeShape(activeShape)">
            {{ t('annotate.delete') }}
          </Button>
          <Button size="small" :type="showLabels ? 'primary' : 'default'" @click="toggleShowLabels">
            {{ t('annotate.labels') }}
          </Button>
        </div>

        <div class="anno-tools__group">
          <Button size="small" :disabled="!currentImage" @click="runNms">{{ t('annotate.nms') }}</Button>
          <Button size="small" :disabled="!activeShape" @click="refineSelected">
            {{ t('annotate.sam') }}
          </Button>
          <Button size="small" :disabled="!currentImage" @click="runAuto">
            {{ t('annotate.auto') }}
          </Button>
        </div>

        <div class="anno-tools__group anno-tools__group--right">
          <span class="anno-save" :class="{ 'is-dirty': dirty }">
            {{ saving ? t('annotate.saving') : dirtyLabel }}
            <em v-if="lastSavedAt" class="mono">{{ lastSavedAt }}</em>
          </span>
          <label class="anno-autosave">
            <span>{{ t('annotate.autoSave') }}</span>
            <Switch v-model:checked="autoSave" size="small" />
          </label>
          <Button size="small" :loading="saving" :disabled="!currentImage" @click="saveNow(false)">
            {{ t('annotate.save') }}
          </Button>
          <Button
            size="small"
            type="primary"
            :disabled="!currentImage || currentImage.annotation_status === 'pending_review'"
            @click="submitReview"
          >
            {{ t('annotate.submit') }}
          </Button>
          <template v-if="currentImage?.annotation_status === 'pending_review'">
            <Button size="small" type="primary" ghost @click="reviewImage('pass')">
              {{ t('annotate.approve') }}
            </Button>
            <Button size="small" danger ghost @click="reviewImage('reject')">
              {{ t('annotate.reject') }}
            </Button>
          </template>
        </div>
      </div>

      <div class="anno-stage">
        <div ref="canvasHost" class="anno-canvas" />
        <div v-if="!currentImage" class="anno-placeholder">
          <div>{{ loadingImage ? t('annotate.loading') : t('annotate.pickImage') }}</div>
        </div>
        <div v-if="loadingImage" class="anno-loading">{{ t('annotate.loading') }}</div>
      </div>

      <footer class="anno-status">
        <span class="mono">{{ t('annotate.shapeCount', { n: shapes.length }) }}</span>
        <span class="anno-status__sep" />
        <span class="mono">{{ t('annotate.hint') }}</span>
        <span class="anno-status__spacer" />
        <button class="link" type="button" @click="goRelative(-1)">← {{ t('annotate.prev') }}</button>
        <button class="link" type="button" @click="goRelative(1)">{{ t('annotate.next') }} →</button>
      </footer>
    </section>

    <aside class="anno-panel">
      <section class="anno-panel__section">
        <h3 class="anno-panel__title">
          {{ t('annotate.categories') }}
          <em class="mono">{{ categories.length }}</em>
        </h3>
        <div class="anno-cats">
          <button
            v-for="item in categories"
            :key="item.id"
            type="button"
            class="anno-cat"
            :class="{ 'is-active': item.id === activeCategoryId }"
            @click="assignCategory(item.id)"
          >
            <i class="anno-cat__dot" :style="{ background: item.color || 'var(--accent)' }" />
            {{ item.name }}
          </button>
          <span v-if="!categories.length" class="anno-empty">{{ t('annotate.noCategories') }}</span>
        </div>
      </section>

      <section class="anno-panel__section anno-panel__section--grow">
        <h3 class="anno-panel__title">
          {{ t('annotate.layers') }}
          <em class="mono">{{ shapes.length }}</em>
        </h3>
        <div class="anno-layers">
          <div
            v-for="shape in shapes"
            :key="shape.uuid"
            class="anno-layer"
            :class="{ 'is-active': shape.uuid === activeUuid, 'is-hidden': shape.hide }"
            @click="selectShape(shape)"
          >
            <i class="anno-layer__swatch" :style="{ background: shape.strokeStyle }" />
            <span class="anno-layer__name">{{ categoryName(shape.categoryId) }}</span>
            <span class="anno-layer__conf mono">
              {{ shape.confidence == null ? t('annotate.manual') : shape.confidence.toFixed(2) }}
            </span>
            <button
              class="anno-icon"
              type="button"
              :title="t('annotate.hide')"
              @click.stop="toggleHide(shape)"
            >
              {{ shape.hide ? '◌' : '◉' }}
            </button>
            <button
              class="anno-icon"
              type="button"
              :title="t('annotate.delete')"
              @click.stop="removeShape(shape)"
            >
              ×
            </button>
          </div>
          <div v-if="!shapes.length" class="anno-empty">{{ t('annotate.noShapes') }}</div>
        </div>
      </section>

      <section class="anno-panel__section">
        <h3 class="anno-panel__title">
          {{ t('annotate.history') }}
          <em class="mono">{{ current?.history.length ?? 0 }}</em>
        </h3>
        <div class="anno-history">
          <div v-for="row in (current?.history ?? []).slice(-4).reverse()" :key="row.id" class="anno-history__row">
            <span class="mono">v{{ row.version }}</span>
            <span class="anno-history__action">{{ row.action }}</span>
            <span class="mono text-tertiary">{{ row.operator_id }}</span>
          </div>
          <div v-if="!current?.history.length" class="anno-empty">{{ t('annotate.noHistory') }}</div>
        </div>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.anno {
  flex: 1;
  min-height: 0;
  display: flex;
  background: var(--bg-app);
}

/* 左栏：图片列表 */
.anno-side {
  width: 232px;
  flex: none;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  min-height: 0;
}

.anno-side__head {
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  border-bottom: 1px solid var(--border-hairline);
}

.anno-side__list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 6px;
}

.anno-side__foot {
  padding: 6px 10px;
  border-top: 1px solid var(--border-hairline);
  color: var(--text-tertiary);
  font-size: 11px;
}

.anno-thumb {
  width: 100%;
  display: grid;
  grid-template-columns: 34px 1fr auto;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  text-align: left;
}

.anno-thumb:hover {
  background: var(--bg-hover);
}

.anno-thumb.is-active {
  background: var(--accent-subtle);
  border-color: var(--accent-border);
  color: var(--text-primary);
}

.anno-thumb__idx {
  font-size: 10px;
  color: var(--text-muted);
}

.anno-thumb__name {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.anno-thumb__meta {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: var(--text-tertiary);
}

/* 中栏 */
.anno-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.anno-bar {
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

.anno-bar__crumbs {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-tertiary);
  min-width: 0;
}

.anno-bar__file {
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.anno-bar__meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  flex: none;
}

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

.anno-tools {
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.anno-tools__group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.anno-tools__group--right {
  margin-left: auto;
}

.anno-save {
  font-size: 11px;
  color: var(--text-tertiary);
}

.anno-save.is-dirty {
  color: var(--warning-text);
}

.anno-save em {
  font-style: normal;
  margin-left: 4px;
  color: var(--text-muted);
}

.anno-autosave {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.anno-stage {
  position: relative;
  flex: 1;
  min-height: 0;
  background: var(--bg-canvas);
}

.anno-canvas {
  position: absolute;
  inset: 0;
}

.anno-placeholder {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  color: var(--text-muted);
  font-size: 13px;
  pointer-events: none;
}

.anno-loading {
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

.anno-status {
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

.anno-status__sep {
  width: 1px;
  height: 12px;
  background: var(--border-hairline);
}

.anno-status__spacer {
  flex: 1;
}

/* 右栏 */
.anno-panel {
  width: 288px;
  flex: none;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-left: 1px solid var(--border-hairline);
  background: var(--bg-surface);
}

.anno-panel__section {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-hairline);
  min-height: 0;
}

.anno-panel__section--grow {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.anno-panel__title {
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

.anno-panel__title em {
  font-style: normal;
  color: var(--text-muted);
}

.anno-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.anno-cat {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--border-soft);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}

.anno-cat.is-active {
  border-color: var(--accent-border);
  background: var(--accent-subtle);
  color: var(--text-primary);
}

.anno-cat__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.anno-layers {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.anno-layer {
  display: grid;
  grid-template-columns: 10px 1fr 44px 20px 18px;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border-radius: 5px;
  border: 1px solid transparent;
  cursor: pointer;
  font-size: 12px;
  color: var(--text-secondary);
}

.anno-layer:hover {
  background: var(--bg-hover);
}

.anno-layer.is-active {
  background: var(--accent-subtle);
  border-color: var(--accent-border);
  color: var(--text-primary);
}

.anno-layer.is-hidden {
  opacity: 0.45;
}

.anno-layer__swatch {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  box-shadow: 0 0 0 1px var(--border-strong);
}

.anno-layer__name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.anno-layer__conf {
  font-size: 10px;
  color: var(--text-tertiary);
  text-align: right;
}

.anno-icon {
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 12px;
  line-height: 1;
  padding: 2px;
}

.anno-icon:hover {
  color: var(--danger-text);
}

.anno-history {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.anno-history__row {
  display: grid;
  grid-template-columns: 32px 1fr 32px;
  gap: 6px;
  font-size: 11px;
  color: var(--text-secondary);
}

.anno-history__action {
  color: var(--text-tertiary);
}

.anno-empty {
  padding: 10px 2px;
  font-size: 11px;
  color: var(--text-muted);
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
  background: var(--text-muted);
}

.dot--success {
  background: var(--success);
}
.dot--warning {
  background: var(--warning);
}
.dot--danger {
  background: var(--danger);
}
.dot--info {
  background: var(--info);
}
.dot--muted {
  background: var(--text-muted);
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
