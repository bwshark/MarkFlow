/** 项目域 API（规格 §11.2）。 */

import { del, get, post, put, type Page } from './client';

export type TaskType = 'detection' | 'segmentation';

export interface ProjectOut {
  id: number;
  name: string;
  description: string | null;
  task_type: string;
  status: number;
  storage_path: string;
  owner_user_id: number;
  my_role: string | null;
  created_at: string;
  updated_at: string;
}

export const projectApi = {
  list() {
    return get<Page<ProjectOut>>('/projects');
  },
  create(payload: { name: string; description?: string; task_type: TaskType }) {
    return post<ProjectOut>('/projects', payload);
  },
  get(id: number) {
    return get<ProjectOut>(`/projects/${id}`);
  },
  update(id: number, payload: { name?: string; description?: string }) {
    return put<ProjectOut>(`/projects/${id}`, payload);
  },
  remove(id: number) {
    return del<null>(`/projects/${id}`);
  },
};
