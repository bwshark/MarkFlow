/**
 * 图片素材 / 标注读写 / 审核 / 自动标注 API（规格 §11.4）。
 *
 * 画布工作台的数据流：
 *   imageApi.list → imageApi.fileBlob（背景图）
 *   annotationApi.bundle → 画布渲染 → annotationApi.save（全量替换 + diff 留痕）
 *   annotationApi.submit → 审核员 annotationApi.review
 */

import client, { get, post, put, type Page } from './client';

export type ShapeType = 'box' | 'polygon' | 'mask' | 'track';
export type AnnotationSource =
  | 'manual'
  | 'vlm_rex'
  | 'vlm_locate'
  | 'sam21'
  | 'sam3'
  | 'track'
  | 'import';
export type ImageStatus =
  | 'unannotated'
  | 'pending_review'
  | 'approved'
  | 'rejected'
  | 'auto_generated';

export interface ImageListItem {
  id: number;
  dataset_id: number;
  filename: string;
  width: number;
  height: number;
  file_size: number;
  split: string;
  annotation_status: ImageStatus;
  annotation_version: number;
  annotation_count: number;
  is_golden: boolean;
  created_at: string | null;
}

export interface ImageMeta {
  id: number;
  dataset_id: number;
  filename: string;
  width: number;
  height: number;
  split: string;
  annotation_status: ImageStatus;
  annotation_version: number;
  is_golden: boolean;
}

export interface AnnotationItem {
  id: number;
  image_id: number;
  category_id: number;
  category_name: string;
  shape_type: ShapeType;
  /** box=[xc,yc,w,h]；polygon=[[x,y],...]（均为归一化） */
  geometry: number[] | number[][];
  confidence: number | null;
  source: AnnotationSource;
  hidden: boolean;
  noise_state: string;
  provenance: Record<string, unknown> | null;
}

export interface AnnotationIn {
  id?: number | null;
  category_id: number;
  shape_type: ShapeType;
  geometry: number[] | number[][];
  confidence?: number | null;
  hidden?: boolean;
}

export interface AnnotationHistory {
  id: number;
  version: number;
  action: string;
  operator_id: number;
  reject_reason: string | null;
  diff: Record<string, unknown>;
  created_at: string;
}

export interface AnnotationBundle {
  image: ImageMeta;
  annotations: AnnotationItem[];
  history: AnnotationHistory[];
}

export interface ImageStatusOut {
  image_id: number;
  annotation_status: ImageStatus;
  annotation_version: number;
  annotation_count: number;
}

export interface DiffOut {
  image_id: number;
  from_version: number;
  to_version: number;
  added: Array<Record<string, unknown>>;
  removed: Array<Record<string, unknown>>;
  modified: Array<Record<string, unknown>>;
}

export interface AutoAnnotatePayload {
  engine?: string | null;
  ontology?: Record<string, string> | null;
  conf_threshold?: number;
  iou_threshold?: number;
  apply_nms?: boolean;
  overwrite?: boolean;
  include_golden?: boolean;
  max_images?: number | null;
  /** 预跑：只检测统计，不写标注（用于校准耗时与框数预估）。 */
  dry_run?: boolean;
}

export interface AutoPreviewItem {
  image_id: number;
  filename: string;
  boxes: number;
  avg_confidence: number | null;
}

export interface AutoAnnotateOut {
  dataset_id: number;
  engine: string;
  engine_version: string;
  engine_mode: string;
  images_total: number;
  images_processed: number;
  images_skipped: number;
  annotations_created: number;
  annotations_removed: number;
  elapsed_ms: number;
  dry_run: boolean;
  preview: AutoPreviewItem[];
  errors: string[];
}

export const imageApi = {
  /** 数据集图片列表（工作台左栏）。 */
  list(
    datasetId: number,
    params: { page?: number; page_size?: number; status?: string; keyword?: string } = {},
  ) {
    return get<Page<ImageListItem>>(`/datasets/${datasetId}/files`, params);
  },
  /** 单图元信息。 */
  detail(imageId: number) {
    return get<ImageListItem>(`/images/${imageId}`);
  },
  /** 取素材二进制（带 Bearer，前端转 objectURL 供 canvas 使用）。 */
  async fileBlob(imageId: number): Promise<Blob> {
    const resp = await client.get<Blob>(`/images/${imageId}/file`, { responseType: 'blob' });
    return resp.data;
  },
};

export const annotationApi = {
  /** 一次性加载：图片元信息 + 当前标注 + 留痕历史。 */
  bundle(imageId: number) {
    return get<AnnotationBundle>(`/images/${imageId}/annotations`);
  },
  /** 全量替换保存（未出现的既有标注视为删除，记入 diff）。 */
  save(imageId: number, annotations: AnnotationIn[], comment?: string) {
    return put<AnnotationBundle>(`/images/${imageId}/annotations`, { annotations, comment });
  },
  /** 提交审核。 */
  submit(imageId: number) {
    return post<ImageStatusOut>(`/images/${imageId}/submit`);
  },
  /** 审核通过 / 驳回（驳回必须附原因）。 */
  review(imageId: number, action: 'pass' | 'reject', reason?: string) {
    return post<ImageStatusOut>(`/images/${imageId}/review`, { action, reason });
  },
  /** 对当前框执行 NMS。 */
  nms(imageId: number, iouThreshold = 0.5, categoryAware = true) {
    return post<{ image_id: number; kept: number; removed: number; removed_ids: number[] }>(
      `/images/${imageId}/nms`,
      { iou_threshold: iouThreshold, category_aware: categoryAware },
    );
  },
  /** 版本 diff。 */
  diff(imageId: number, fromVersion?: number, toVersion?: number) {
    return get<DiffOut>(`/images/${imageId}/diff`, {
      from_v: fromVersion,
      to_v: toVersion,
    });
  },
  /** 图片 + 标签血缘。 */
  provenance(imageId: number) {
    return get<{
      image_id: number;
      filename: string;
      image_provenance: Record<string, unknown> | null;
      annotations: Array<{
        annotation_id: number;
        source: string;
        confidence: number | null;
        noise_state: string;
        provenance: Record<string, unknown> | null;
      }>;
      history_count: number;
    }>(`/images/${imageId}/provenance`);
  },
};

export const autolabelApi = {
  /** 数据集一键自动标注（VLM 主链路）。 */
  auto(datasetId: number, payload: AutoAnnotatePayload = {}) {
    return post<AutoAnnotateOut>(`/datasets/${datasetId}/annotate/auto`, payload);
  },
  /** 框 → Mask 多边形精修（SAM2.1）。 */
  samMask(datasetId: number, payload: { image_id: number; annotation_ids?: number[] }) {
    return post<{
      image_id: number;
      refined: number;
      extra_refined: number;
      skipped: number;
      polygons: Array<Record<string, unknown>>;
    }>(`/datasets/${datasetId}/annotate/sam-mask`, payload);
  },
};

export const reviewApi = {
  /** 项目待审核队列。 */
  queue(projectId: number, params: { page?: number; page_size?: number } = {}) {
    return get<
      Page<{
        image_id: number;
        filename: string;
        dataset_id: number;
        dataset_name: string;
        annotation_count: number;
        annotation_version: number;
        updated_at: string;
      }>
    >(`/projects/${projectId}/review/queue`, params);
  },
};
