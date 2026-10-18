<script setup lang="ts">
/** 项目列表（视觉基准：prototype/projects.html）。列表 + 新建项目 + 进入数据集。 */

import { computed, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Button, Form, Input, Modal, Select, Table, message } from 'ant-design-vue';
import { useI18n } from 'vue-i18n';

import { ApiError } from '@/api/client';
import { projectApi, type ProjectOut, type TaskType } from '@/api/projects';
import { useContextStore } from '@/stores/context';

const { t } = useI18n();
const router = useRouter();
const ctx = useContextStore();

const loading = ref(false);
const rows = ref<ProjectOut[]>([]);
const createOpen = ref(false);
const creating = ref(false);

const form = reactive<{ name: string; description: string; task_type: TaskType }>({
  name: '',
  description: '',
  task_type: 'detection',
});

const taskOptions = computed(() => [
  { label: t('projects.detection'), value: 'detection' },
  { label: t('projects.segmentation'), value: 'segmentation' },
]);

const columns = computed(() => [
  { title: t('projects.colName'), dataIndex: 'name', key: 'name' },
  { title: t('projects.colTask'), dataIndex: 'task_type', key: 'task_type', width: 130 },
  { title: t('projects.colStatus'), key: 'status', width: 110 },
  { title: t('projects.colCreated'), key: 'created_at', width: 180 },
  { title: '', key: 'actions', width: 110, align: 'right' as const },
]);

async function load(): Promise<void> {
  loading.value = true;
  try {
    const page = await projectApi.list();
    rows.value = page.items;
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('projects.loadFailed'));
  } finally {
    loading.value = false;
  }
}

function openCreate(): void {
  form.name = '';
  form.description = '';
  form.task_type = 'detection';
  createOpen.value = true;
}

function openProject(project: ProjectOut): void {
  ctx.setProject(project.id);
  ctx.clearDataset();
  void router.push(`/app/projects/${project.id}/datasets`);
}

async function submitCreate(): Promise<void> {
  if (!form.name.trim()) {
    return;
  }
  creating.value = true;
  try {
    const created = await projectApi.create({
      name: form.name.trim(),
      description: form.description.trim() || undefined,
      task_type: form.task_type,
    });
    message.success(t('projects.createSuccess'));
    createOpen.value = false;
    await load();
    openProject(created);
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : t('projects.createFailed'));
  } finally {
    creating.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div class="page-head__main">
        <h1 class="page-title">{{ t('projects.title') }}</h1>
        <div class="page-sub">{{ t('projects.subtitle') }}</div>
      </div>
      <div class="page-actions">
        <Button type="primary" @click="openCreate">{{ t('projects.newProject') }}</Button>
      </div>
    </div>

    <section class="panel">
      <Table
        :columns="columns"
        :data-source="rows"
        :loading="loading"
        row-key="id"
        :pagination="false"
        :locale="{ emptyText: t('projects.emptyDesc') }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'task_type'">
            <span
              class="type-badge"
              :class="record.task_type === 'segmentation' ? 'type-badge--segmentation' : 'type-badge--detection'"
            >
              {{ record.task_type }}
            </span>
          </template>
          <template v-else-if="column.key === 'status'">
            <span class="row gap-6"><i class="dot dot--success" />{{ t('projects.statusActive') }}</span>
          </template>
          <template v-else-if="column.key === 'created_at'">
            <span class="mono dim">{{ new Date(record.created_at).toLocaleString() }}</span>
          </template>
          <template v-else-if="column.key === 'actions'">
            <Button size="small" @click="openProject(record as ProjectOut)">{{ t('projects.open') }}</Button>
          </template>
        </template>
      </Table>
    </section>

    <Modal
      v-model:open="createOpen"
      :title="t('projects.newProject')"
      :confirm-loading="creating"
      :ok-text="t('projects.create')"
      :cancel-text="t('projects.cancel')"
      @ok="submitCreate"
    >
      <Form layout="vertical" style="margin-top: 8px">
        <Form.Item :label="t('projects.name')" required>
          <Input
            v-model:value="form.name"
            :placeholder="t('projects.namePlaceholder')"
            @press-enter="submitCreate"
          />
        </Form.Item>
        <Form.Item :label="t('projects.description')">
          <Input v-model:value="form.description" :placeholder="t('projects.descriptionPlaceholder')" />
        </Form.Item>
        <Form.Item :label="t('projects.taskType')" :extra="t('projects.taskTypeHint')">
          <Select v-model:value="form.task_type" :options="taskOptions" style="width: 100%" />
        </Form.Item>
      </Form>
    </Modal>
  </div>
</template>
