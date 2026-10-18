/** 认证状态（Pinia）：双令牌持久化 + 登录/登出（设计 §2.2 / 规格 §11.1）。 */

import { defineStore } from 'pinia';
import { ref } from 'vue';

import { ApiError } from '@/api/client';
import { authApi, type TokenPair } from '@/api/auth';

const ACCESS_KEY = 'mf.access_token';
const REFRESH_KEY = 'mf.refresh_token';
const USER_KEY = 'mf.username';

export const useAuthStore = defineStore('auth', () => {
  const accessToken = ref<string>(localStorage.getItem(ACCESS_KEY) ?? '');
  const refreshToken = ref<string>(localStorage.getItem(REFRESH_KEY) ?? '');
  const username = ref<string>(localStorage.getItem(USER_KEY) ?? '');
  const loggingIn = ref(false);
  const error = ref('');

  async function login(usernameVal: string, passwordVal: string): Promise<void> {
    loggingIn.value = true;
    error.value = '';
    try {
      const tokens: TokenPair = await authApi.login({ username: usernameVal, password: passwordVal });
      accessToken.value = tokens.access_token;
      refreshToken.value = tokens.refresh_token;
      username.value = usernameVal;
      localStorage.setItem(ACCESS_KEY, tokens.access_token);
      localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
      localStorage.setItem(USER_KEY, usernameVal);
    } catch (e) {
      error.value = e instanceof ApiError ? e.message : '登录失败，请稍后重试';
      throw e;
    } finally {
      loggingIn.value = false;
    }
  }

  function logout(): void {
    accessToken.value = '';
    refreshToken.value = '';
    username.value = '';
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
  }

  return { accessToken, refreshToken, username, loggingIn, error, login, logout };
});
