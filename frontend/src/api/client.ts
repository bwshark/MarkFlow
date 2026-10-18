/**
 * 统一 API 客户端（设计 §2.1 / 规格 §11 信封）。
 *
 * 响应统一为 { code, data, message }：code=0 成功；否则抛 ApiError（code 业务码）。
 * 请求拦截注入 Bearer；token 持久化于 localStorage（key 见 auth store）。
 */

import axios, { AxiosError, type AxiosResponse } from 'axios';

export interface ApiEnvelope<T> {
  code: number;
  data: T;
  message: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export class ApiError extends Error {
  code: number;
  constructor(code: number, message: string) {
    super(message);
    this.code = code;
    this.name = 'ApiError';
  }
}

const ACCESS_KEY = 'mf.access_token';

const client = axios.create({
  baseURL: import.meta.env.VITE_API_BASE ?? '/api/v1',
  timeout: 60_000,
});

client.interceptors.request.use((config) => {
  const token = localStorage.getItem(ACCESS_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

client.interceptors.response.use(
  (resp: AxiosResponse<ApiEnvelope<unknown>>) => {
    const body = resp.data;
    if (body && typeof body.code === 'number' && body.code !== 0) {
      throw new ApiError(body.code, body.message);
    }
    return resp;
  },
  (error: AxiosError<ApiEnvelope<unknown>>) => {
    const body = error.response?.data;
    if (body && typeof body.code === 'number') {
      throw new ApiError(body.code, body.message);
    }
    throw new ApiError(-1, error.message || '网络异常');
  },
);

export async function get<T>(url: string, params?: unknown): Promise<T> {
  const r = await client.get<ApiEnvelope<T>>(url, { params });
  return r.data.data as T;
}

export async function post<T>(url: string, payload?: unknown): Promise<T> {
  const r = await client.post<ApiEnvelope<T>>(url, payload);
  return r.data.data as T;
}

export async function put<T>(url: string, payload?: unknown): Promise<T> {
  const r = await client.put<ApiEnvelope<T>>(url, payload);
  return r.data.data as T;
}

export async function del<T>(url: string): Promise<T> {
  const r = await client.delete<ApiEnvelope<T>>(url);
  return r.data.data as T;
}

export default client;
