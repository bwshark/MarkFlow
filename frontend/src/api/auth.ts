/** 认证域 API（规格 §11.1）。 */

import { post } from './client';

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface LoginPayload {
  username: string;
  password: string;
}

export const authApi = {
  login(payload: LoginPayload) {
    return post<TokenPair>('/auth/login', payload);
  },
};
