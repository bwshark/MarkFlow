<script setup lang="ts">
/**
 * 上传素材（视觉基准：prototype/upload.html）。
 * 小文件（≤8MB）走单文件直传；大文件自动分片（init → chunk… → complete），串行队列 + 进度。
 */

import { computed, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Button, Progress, message } from 'ant-design-vue';
import { useI18n } from 'vue-i18n';

import { ApiError } from '@/api/client';
import { datasetApi, type DatasetOut } from '@/api/datasets';
import { uploadApi } from '@/api/upload';
import { useContextStore } from '@/stores/context';

type Status = 'pending' | 'uploading' | 'done' | 'error';

interface Entry {
  id: number;
  file: File;
  name: string;
  size: number;
  progress: number;
  status: Status;
  error: string;
}

const CHUNK = 8 * 1024 * 1024;

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const ctx = useContextStore();

const projectId = computed<number>(() => Number(route.params.projectId));
const datasetId = computed<number>(() => Number(route.params.datasetId));
const dataset = ref<DatasetOut | null>(null);
const entries = reactive<Entry[]>([]);
const dragging = ref(false);
const inputRef = ref<HTMLInputElement | null>(null);

let seq = 0;
let pumping = false;
const queue: number[] = [];

const ready = computed(() => Number.isFinite(datasetId.value) && datasetId.value > 0);

const accept = computed(() => {
  const kind = dataset.value?.kind ?? 'image';
  if (kind === 'video') return 'video/*';
  if (kind === 'labelme') return '.json,.xml,.zip,image/*';
  return 'image/*';
});

function humanSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function statusText(status: Status): string {
  const map: Record<Status, string> = {
    pending: t('uploadPage.statusPending'),
    uploading: t('uploadPage.statusUploading'),
    done: t('uploadPage.statusDone'),
    error: t('uploadPage.statusError'),
  };
  return map[status];
}

function statusType(status: Status): 'success' | 'exception' | 'active' | 'normal' {
  if (status === 'done') return 'success';
  if (status === 'error') return 'exception';
  if (status === 'uploading') return 'active';
  return 'normal';
}

async function uploadOne(idx: number): Promise<void> {
  const e = entries[idx];
  e.status = 'uploading';
  e.progress = 0;
  e.error = '';
  try {
    if (e.size <= CHUNK) {
      await uploadApi.singleFile(datasetId.value, e.file, e.name);
      e.progress = 100;
    } else {
      const init = await uploadApi.init(datasetId.value, {
        filename: e.name,
        total_size: e.size,
        mime_type: e.file.type || undefined,
      });
      const total = init.total_chunks;
      for (let i = 0; i < total; i++) {
        const start = i * init.chunk_size;
        const blob = e.file.slice(start, Math.min(start + init.chunk_size, e.size));
        await uploadApi.chunk(datasetId.value, init.upload_id, i, blob, e.name);
        e.progress = Math.round(((i + 1) / total) * 100);
      }
      await uploadApi.complete(datasetId.value, init.upload_id);
    }
    e.status = 'done';
    e.progress = 100;
  } catch (err) {
    e.status = 'error';
    e.error = err instanceof ApiError ? err.message : t('uploadPage.uploadFailed');
  }
}

async function pump(): Promise<void> {
  if (pumping) {
    return;
  }
  pumping = true;
  try {
    while (queue.length) {
      const idx = queue.shift();
      if (idx === undefined) break;
      await uploadOne(idx);
    }
  } finally {
    pumping = false;
  }
}

function enqueue(idx: number): void {
  queue.push(idx);
  void pump();
}

function addFiles(list: FileList | null): void {
  if (!list || !ready.value) {
    return;
  }
  for (const file of Array.from(list)) {
    entries.push({
      id: ++seq,
      file,
      name: file.name,
      size: file.size,
      progress: 0,
      status: 'pending',
      error: '',
    });
    enqueue(entries.length - 1);
  }
}

function retry(idx: number): void {
  entries[idx].status = 'pending';
  enqueue(idx);
}

function clearDone(): void {
  for (let i = entries.length - 1; i >= 0; i--) {
    if (entries[i].status === 'done') {
      entries.splice(i, 1);
    }
  }
}

function pick(): void {
  inputRef.value?.click();
}

function onPick(event: Event): void {
  addFiles((event.target as HTMLInputElement).files);
  (event.target as HTMLInputElement).value = '';
}

function onDrop(event: DragEvent): void {
  dragging.value = false;
  addFiles(event.dataTransfer?.files ?? null);
}

function onDragOver(event: DragEvent): void {
  event.preventDefault();
  dragging.value = true;
}

function onDragLeave(): void {
  dragging.value = false;
}

function backToDatasets(): void {
  void router.push(`/app/projects/${projectId.value}/datasets`);
}

async function loadDataset(): Promise<void> {
  if (!ready.value) {
    return;
  }
  try {
    dataset.value = await datasetApi.get(datasetId.value);
    ctx.setProject(projectId.value);
    ctx.setDataset(datasetId.value);
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('datasetPage.loadFailed'));
  }
}

onMounted(loadDataset);
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div class="page-head__main">
        <h1 class="page-title">{{ t('uploadPage.title') }}</h1>
        <div class="page-sub">
          <button class="link" type="button" @click="backToDatasets">{{ t('uploadPage.backToDatasets') }}</button>
          <span v-if="dataset">/ {{ dataset.name }}</span>
          <span class="muted">· {{ t('uploadPage.subtitle') }}</span>
        </div>
      </div>
      <div class="page-actions">
        <Button :disabled="!entries.length" @click="clearDone">{{ t('uploadPage.clear') }}</Button>
      </div>
    </div>

    <section v-if="!ready" class="panel">
      <div class="empty">
        <div class="empty__title">{{ t('uploadPage.title') }}</div>
        <p class="empty__desc">{{ t('uploadPage.noDataset') }}</p>
      </div>
    </section>

    <template v-else>
      <section
        class="dropzone"
        :class="{ 'is-active': dragging }"
        role="button"
        tabindex="0"
        @click="pick"
        @keydown.enter.prevent="pick"
        @dragover="onDragOver"
        @dragleave="onDragLeave"
        @drop.prevent="onDrop"
      >
        <input ref="inputRef" class="hidden-input" type="file" multiple :accept="accept" @change="onPick" />
        <div class="dropzone__hint">
          {{ dragging ? t('uploadPage.dropActive') : t('uploadPage.dropHint') }}
        </div>
        <Button type="primary" @click.stop="pick">{{ t('uploadPage.chooseFiles') }}</Button>
      </section>

      <section v-if="entries.length" class="panel">
        <div class="panel__head">
          <div class="panel__title">{{ t('uploadPage.colFile') }} · {{ entries.length }}</div>
        </div>
        <div class="up-list">
          <div v-for="(e, idx) in entries" :key="e.id" class="up-row">
            <span class="up-name ellipsis" :title="e.name">{{ e.name }}</span>
            <span class="up-size mono dim">{{ humanSize(e.size) }}</span>
            <Progress
              class="up-bar"
              :percent="e.progress"
              :status="statusType(e.status)"
              :show-info="false"
              size="small"
            />
            <span class="up-status dim-2">{{ e.error || statusText(e.status) }}</span>
            <Button v-if="e.status === 'error'" size="small" @click="retry(idx)">{{ t('uploadPage.retry') }}</Button>
            <span v-else class="up-pct mono">{{ e.progress }}%</span>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.hidden-input {
  display: none;
}
.dropzone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  min-height: 180px;
  padding: 32px;
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  cursor: pointer;
  transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease);
}
.dropzone:hover,
.dropzone.is-active {
  border-color: var(--accent);
  background: var(--accent-subtle);
}
.dropzone__hint {
  font-size: 13px;
  color: var(--text-secondary);
}
.up-list {
  display: flex;
  flex-direction: column;
}
.up-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 90px 180px minmax(80px, 140px) 64px;
  align-items: center;
  gap: 12px;
  padding: 10px 16px;
  border-top: 1px solid var(--border-hairline);
  font-size: 12px;
}
.up-row:first-child {
  border-top: none;
}
.up-name {
  min-width: 0;
  color: var(--text-primary);
}
.up-bar {
  margin: 0;
}
.up-pct {
  text-align: right;
  color: var(--text-tertiary);
}
</style>
