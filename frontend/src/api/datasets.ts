/** 数据集域 API（规格 §11.3）。 */

import { del, get, post, put, type Page } from './client';

export type DatasetKind = 'image' | 'video' | 'labelme';

export interface CategoryCount {
  category_id: number;
  name: string;
  count: number;
}

export interface DatasetStats {
  file_count: number;
  annotation_count: number;
  category_distribution: CategoryCount[];
  empty_annotation_count: number;
}

export interface DatasetOut {
  id: number;
  project_id: number;
  name: string;
  kind: string;
  source_path: string;
  file_count: number;
  annotation_count: number;
  split_ratio: string | null;
  status: number;
  stats: DatasetStats;
  created_at: string;
  updated_at: string;
}

export const datasetApi = {
  list(projectId: number) {
    return get<Page<DatasetOut>>(`/projects/${projectId}/datasets`);
  },
  create(projectId: number, payload: { name: string; kind: DatasetKind }) {
    return post<DatasetOut>(`/projects/${projectId}/datasets`, payload);
  },
  get(datasetId: number) {
    return get<DatasetOut>(`/datasets/${datasetId}`);
  },
  update(datasetId: number, payload: { name?: string; split_ratio?: string; status?: number }) {
    return put<DatasetOut>(`/datasets/${datasetId}`, payload);
  },
  remove(datasetId: number) {
    return del<null>(`/datasets/${datasetId}`);
  },
  stats(datasetId: number) {
    return get<DatasetStats>(`/datasets/${datasetId}/stats`);
  },
};
