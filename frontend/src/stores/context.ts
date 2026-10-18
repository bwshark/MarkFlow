/**
 * 工作上下文（Pinia）：当前项目 / 数据集选择，持久化以便侧栏「数据集」「上传」直达。
 * 仅在用户从列表钻取时更新，不承担权限判断（权限在后端守卫）。
 *
 * `pendingReview` 为项目待审核图片数（侧栏「审核台」徽标），由壳层拉取、审核台回写；
 * 不持久化——它是时效性状态，跨会话复用会误导。
 */

import { defineStore } from 'pinia';
import { ref } from 'vue';

const PROJECT_KEY = 'mf.project_id';
const DATASET_KEY = 'mf.dataset_id';

function readNumber(key: string): number | null {
  const raw = localStorage.getItem(key);
  const value = raw ? Number(raw) : NaN;
  return Number.isFinite(value) && value > 0 ? value : null;
}

export const useContextStore = defineStore('context', () => {
  const projectId = ref<number | null>(readNumber(PROJECT_KEY));
  const datasetId = ref<number | null>(readNumber(DATASET_KEY));
  /** 项目待审核数（null = 尚未拉取，侧栏不显示徽标）。 */
  const pendingReview = ref<number | null>(null);

  function setProject(id: number): void {
    projectId.value = id;
    localStorage.setItem(PROJECT_KEY, String(id));
  }

  function setDataset(id: number): void {
    datasetId.value = id;
    localStorage.setItem(DATASET_KEY, String(id));
  }

  function setPendingReview(count: number | null): void {
    pendingReview.value = count;
  }

  function clearDataset(): void {
    datasetId.value = null;
    localStorage.removeItem(DATASET_KEY);
  }

  function clear(): void {
    projectId.value = null;
    datasetId.value = null;
    pendingReview.value = null;
    localStorage.removeItem(PROJECT_KEY);
    localStorage.removeItem(DATASET_KEY);
  }

  return { projectId, datasetId, pendingReview, setProject, setDataset, setPendingReview, clearDataset, clear };
});
