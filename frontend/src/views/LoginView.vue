<script setup lang="ts">
/**
 * 登录页（视觉基准：prototype/login.html）。
 * T01 骨架：认证接口随 T02 提供、登录守卫随 T03 接线；此处点击「进入工作区」进入壳层。
 * 全部文案走 i18n key；角色切换 / 记住此设备 / 密码显隐为本地演示态。
 */

import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Button, Input } from 'ant-design-vue';
import BrandMark from '@/components/BrandMark.vue';
import MfIcon from '@/components/MfIcon.vue';
import { useUiStore } from '@/stores/ui';
import { useAuthStore } from '@/stores/auth';
import { useI18n } from 'vue-i18n';

const { t } = useI18n();
const router = useRouter();
const ui = useUiStore();
const auth = useAuthStore();

const ROLE_IDS = ['annotator', 'reviewer', 'trainer', 'quality'] as const;
type RoleId = (typeof ROLE_IDS)[number];

const ROLE_LABEL_KEYS: Record<RoleId, string> = {
  annotator: 'login.roleAnnotator',
  reviewer: 'login.roleReviewer',
  trainer: 'login.roleTrainer',
  quality: 'login.roleQuality',
};

const activeRole = ref<RoleId>('annotator');
const username = ref('lin.qy');
const password = ref('markflow-2026');
const passwordVisible = ref(false);
const remember = ref(true);

const themeIcon = computed(() => (ui.theme === 'dark' ? 'i-sun' : 'i-moon'));

async function onSubmit(): Promise<void> {
  try {
    await auth.login(username.value, password.value);
    void router.push('/app');
  } catch {
    // 错误文案由 auth.error 展示，无需额外处理
  }
}
</script>

<template>
  <div class="login">
    <!-- ============ 左：叙事区 ============ -->
    <section class="login__left">
      <div class="login__grid" />

      <div class="login__brand">
        <span class="brand-mark"><BrandMark /></span>
        <div>
          <b>{{ t('common.appName') }}</b>
          <span class="login__brand-tag">{{ t('common.appTagline') }}</span>
        </div>
      </div>

      <div class="login__middle">
        <div class="login__eyebrow"><i />{{ t('login.eyebrow') }}</div>
        <h1 class="login__headline">
          <span>{{ t('login.headlineTop') }}</span>
          <span>{{ t('login.headlineBottom') }}</span>
        </h1>
        <p class="login__sub">
          <span>{{ t('login.subTop') }}</span>
          <span>{{ t('login.subBottom') }}</span>
        </p>

        <div class="login__caps">
          <div class="cap-row">
            <MfIcon name="i-flywheel" />
            <span class="cap-row__label">{{ t('login.capsFlywheelLabel') }}</span>
            <span class="cap-row__num">{{ t('login.capsFlywheelNum') }}</span>
          </div>
          <div class="cap-row">
            <MfIcon name="i-golden" />
            <span class="cap-row__label">{{ t('login.capsGoldenLabel') }}</span>
            <span class="cap-row__num">{{ t('login.capsGoldenNum') }}</span>
          </div>
          <div class="cap-row">
            <MfIcon name="i-layers" />
            <span class="cap-row__label">{{ t('login.capsLineageLabel') }}</span>
            <span class="cap-row__num">{{ t('login.capsLineageNum') }}</span>
          </div>
        </div>
      </div>

      <div class="login__foot">{{ t('login.foot') }}</div>
    </section>

    <!-- ============ 右：登录卡 ============ -->
    <section class="login__right">
      <button
        class="icon-btn login__theme focus-ring"
        type="button"
        :title="t('common.themeToggle')"
        :aria-label="t('common.themeToggle')"
        @click="ui.toggleTheme()"
      >
        <MfIcon :name="themeIcon" />
      </button>

      <form class="login-card" @submit.prevent="onSubmit">
        <div class="row row--between login-card__head">
          <div>
            <h2 class="login-card__title">{{ t('login.cardTitle') }}</h2>
            <div class="login-card__sub">{{ t('login.cardSub') }}</div>
          </div>
          <span class="type-badge type-badge--detection">{{ t('login.taskType') }}</span>
        </div>

        <div class="stack--12 login-card__form">
          <label class="field">
            <span class="field__label">{{ t('login.username') }}</span>
            <Input v-model:value="username" class="input--mono" autocomplete="username" />
          </label>

          <label class="field">
            <span class="field__label">{{ t('login.password') }}</span>
            <span class="pw-wrap">
              <Input
                v-model:value="password"
                class="input--mono"
                :type="passwordVisible ? 'text' : 'password'"
                autocomplete="current-password"
              />
              <button
                class="icon-btn focus-ring"
                type="button"
                :title="passwordVisible ? t('login.hidePassword') : t('login.showPassword')"
                :aria-label="passwordVisible ? t('login.hidePassword') : t('login.showPassword')"
                @click="passwordVisible = !passwordVisible"
              >
                <MfIcon :name="passwordVisible ? 'i-eye-off' : 'i-eye'" cls="ico--14" />
              </button>
            </span>
          </label>

          <div class="field">
            <span class="field__label">{{ t('login.role') }}</span>
            <div class="role-seg" role="group" :aria-label="t('login.role')">
              <button
                v-for="id in ROLE_IDS"
                :key="id"
                class="focus-ring"
                :class="{ 'is-active': activeRole === id }"
                type="button"
                :title="t(ROLE_LABEL_KEYS[id])"
                @click="activeRole = id"
              >
                {{ t(ROLE_LABEL_KEYS[id]) }}
              </button>
            </div>
          </div>

          <div class="login-remember">
            <button
              class="check focus-ring"
              :class="{ 'is-on': remember }"
              type="button"
              :aria-pressed="remember"
              :aria-label="t('login.remember')"
              @click="remember = !remember"
            >
              <MfIcon name="i-check" />
            </button>
            <span>{{ t('login.remember') }}</span>
          </div>

          <div v-if="auth.error" class="login-error" role="alert">
            <MfIcon name="i-lock" cls="ico--12" />
            <span>{{ auth.error }}</span>
          </div>

          <Button type="primary" block class="focus-ring" html-type="submit" :loading="auth.loggingIn">
            {{ t('login.submit') }}
          </Button>

          <div class="login-note">
            <MfIcon name="i-lock" cls="ico--12" />
            <span>{{ t('login.note') }}</span>
          </div>
        </div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.login-error {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--color-background-danger, #fcebeb);
  color: var(--color-text-danger, #a32d2d);
  font-size: 13px;
  border: 0.5px solid var(--color-border-danger, #f09595);
}
</style>
