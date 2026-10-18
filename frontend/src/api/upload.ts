/** 上传/文件管理 API（规格 §11.3 / T03）。 */

import { post, put } from './client';

export interface UploadInit {
  upload_id: string;
  total_chunks: number;
  chunk_size: number;
}

export interface ImageOut {
  id: number;
  dataset_id: number;
  filename: string;
  file_path: string;
  width: number;
  height: number;
  file_size: number;
  md5: string | null;
  split: string;
  annotation_status: string;
  created_at: string;
}

export interface UploadComplete {
  image: ImageOut;
}

export const uploadApi = {
  /** 单文件直传（小文件便捷通道）。 */
  singleFile(datasetId: number, file: File | Blob, filename?: string) {
    const fd = new FormData();
    fd.append('file', file, filename);
    return post<UploadComplete>(`/datasets/${datasetId}/files`, fd);
  },
  /** 初始化分片上传。 */
  init(
    datasetId: number,
    payload: { filename: string; total_size: number; mime_type?: string; md5?: string },
  ) {
    return post<UploadInit>(`/datasets/${datasetId}/upload/init`, payload);
  },
  /** 上传单个分片（multipart，字段名 file）。 */
  chunk(datasetId: number, uploadId: string, index: number, blob: Blob, filename = 'chunk') {
    const fd = new FormData();
    fd.append('file', blob, filename);
    return put<{ upload_id: string; index: number; received: number }>(
      `/datasets/${datasetId}/upload/${uploadId}/chunks/${index}`,
      fd,
    );
  },
  /** 完成分片上传。 */
  complete(datasetId: number, uploadId: string) {
    return post<UploadComplete>(`/datasets/${datasetId}/upload/${uploadId}/complete`);
  },
  /** 中止上传。 */
  abort(datasetId: number, uploadId: string) {
    return post<null>(`/datasets/${datasetId}/upload/${uploadId}/abort`);
  },
};
