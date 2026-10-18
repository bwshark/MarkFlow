<script setup lang="ts">
/** 数据集列表（视觉基准：prototype/dataset.html）。项目下数据集 + 新建 + 进入上传。 */

import { computed, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Button, Form, Input, Modal, Select, Table, message } from 'ant-design-vue';
import { useI18n } from 'vue-i18n';

import { ApiError } from '@/api/client';
import { datasetApi, type DatasetKind, type DatasetOut } from '@/api/datasets';
import { projectApi, type ProjectOut } from '@/api/projects';
import { useContextStore } from '@/stores/context';

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const ctx = useContextStore();

const projectId = computed<number>(() => Number(route.params.projectId));
const project = ref<ProjectOut | null>(null);
const rows = ref<DatasetOut[]>([]);
const loading = ref(false);
const createOpen = ref(false);
const creating = ref(false);

const form = reactive<{ name: string; kind: DatasetKind }>({ name: '', kind: 'image' });

const kindOptions = computed(() => [
  { label: t('datasetPage.kindImage'), value: 'image' },
  { label: t('datasetPage.kindVideo'), value: 'video' },
  { label: t('datasetPage.kindLabelme'), value: 'labelme' },
]);

function kindLabel(kind: string): string {
  if (kind === 'video') return t('datasetPage.kindVideo');
  if (kind === 'labelme') return t('datasetPage.kindLabelme');
  return t('datasetPage.kindImage');
}

function statusLabel(status: number): string {
  return status === 2 ? t('datasetPage.statusReady') : t('datasetPage.statusBuilding');
}

const columns = computed(() => [
  { title: t('datasetPage.colName'), dataIndex: 'name', key: 'name' },
  { title: t('datasetPage.colKind'), key: 'kind', width: 110 },
  { title: t('datasetPage.colFiles'), key: 'file_count', width: 100 },
  { title: t('datasetPage.colAnnotations'), key: 'annotation_count', width: 100 },
  { title: t('datasetPage.colRatio'), dataIndex: 'split_ratio', key: 'split_ratio', width: 100 },
  { title: t('datasetPage.colStatus'), key: 'status', width: 110 },
  { title: '', key: 'actions', width: 236, align: 'right' as const },
]);

async function load(): Promise<void> {
  if (!Number.isFinite(projectId.value) || projectId.value <= 0) {
    return;
  }
  loading.value = true;
  ctx.setProject(projectId.value);
  try {
    const [proj, page] = await Promise.all([
      projectApi.get(projectId.value),
      datasetApi.list(projectId.value),
    ]);
    project.value = proj;
    rows.value = page.items;
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('datasetPage.loadFailed'));
  } finally {
    loading.value = false;
  }
}

function openCreate(): void {
  form.name = '';
  form.kind = 'image';
  createOpen.value = true;
}

async function submitCreate(): Promise<void> {
  if (!form.name.trim()) {
    return;
  }
  creating.value = true;
  try {
    await datasetApi.create(projectId.value, { name: form.name.trim(), kind: form.kind });
    message.success(t('datasetPage.newDataset'));
    createOpen.value = false;
    await load();
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('datasetPage.createFailed'));
  } finally {
    creating.value = false;
  }
}

function goUpload(dataset: DatasetOut): void {
  ctx.setDataset(dataset.id);
  void router.push(`/app/projects/${projectId.value}/datasets/${dataset.id}/upload`);
}

function goAnnotate(dataset: DatasetOut): void {
  ctx.setDataset(dataset.id);
  void router.push(`/app/projects/${projectId.value}/datasets/${dataset.id}/annotate`);
}

function goAuto(dataset: DatasetOut): void {
  ctx.setDataset(dataset.id);
  void router.push(`/app/projects/${projectId.value}/datasets/${dataset.id}/auto`);
}

function backToProjects(): void {
  void router.push('/app/projects');
}

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div class="page-head__main">
        <h1 class="page-title">{{ t('datasetPage.title') }}</h1>
        <div class="page-sub">
          <button class="link" type="button" @click="backToProjects">{{ t('datasetPage.backToProjects') }}</button>
          <span v-if="project">/ {{ project.name }}</span>
        </div>
      </div>
      <div class="page-actions">
        <Button type="primary" @click="openCreate">{{ t('datasetPage.newDataset') }}</Button>
      </div>
    </div>

    <section class="panel">
      <Table
        :columns="columns"
        :data-source="rows"
        :loading="loading"
        row-key="id"
        :pagination="false"
        :locale="{ emptyText: t('datasetPage.emptyDesc') }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'kind'">
            <span class="type-badge type-badge--detection">{{ kindLabel(record.kind) }}</span>
          </template>
          <template v-else-if="column.key === 'file_count'">
            <span class="mono">{{ record.file_count }}</span>
          </template>
          <template v-else-if="column.key === 'annotation_count'">
            <span class="mono">{{ record.annotation_count }}</span>
          </template>
          <template v-else-if="column.key === 'status'">
            <span class="row gap-6">
              <i class="dot" :class="record.status === 2 ? 'dot--success' : 'dot--warning'" />
              {{ statusLabel(record.status) }}
            </span>
          </template>
          <template v-else-if="column.key === 'actions'">
            <span class="row gap-6">
              <Button size="small" :disabled="!record.file_count" @click="goAuto(record as DatasetOut)">
                {{ t('datasetPage.autoAnnotate') }}
              </Button>
              <Button size="small" :disabled="!record.file_count" @click="goAnnotate(record as DatasetOut)">
                {{ t('datasetPage.annotate') }}
              </Button>
              <Button size="small" @click="goUpload(record as DatasetOut)">{{ t('datasetPage.upload') }}</Button>
            </span>
          </template>
        </template>
      </Table>
    </section>

    <Modal
      v-model:open="createOpen"
      :title="t('datasetPage.newDataset')"
      :confirm-loading="creating"
      :ok-text="t('datasetPage.newDataset')"
      :cancel-text="t('projects.cancel')"
      @ok="submitCreate"
    >
      <Form layout="vertical" style="margin-top: 8px">
        <Form.Item :label="t('datasetPage.name')" required>
          <Input
            v-model:value="form.name"
            :placeholder="t('datasetPage.namePlaceholder')"
            @press-enter="submitCreate"
          />
        </Form.Item>
        <Form.Item :label="t('datasetPage.kind')">
          <Select v-model:value="form.kind" :options="kindOptions" style="width: 100%" />
        </Form.Item>
      </Form>
    </Modal>
  </div>
</template>
