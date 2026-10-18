/** 类别字典 API（规格 §11.4）。 */

import { get, post } from './client';

export interface Category {
  id: number;
  project_id: number;
  name: string;
  supercategory: string | null;
  color: string | null;
  enabled: boolean;
  created_at: string;
}

export const categoryApi = {
  list(projectId: number) {
    return get<Category[]>('/categories', { project_id: projectId });
  },
  create(payload: { project_id: number; name: string; color?: string; supercategory?: string }) {
    return post<Category>('/categories', payload);
  },
};
