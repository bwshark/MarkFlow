/**
 * 路由表（设计 §2.2）：登录守卫 + 壳层布局 + 业务子路由。
 *
 * /app 为 AppShell 布局（侧栏/顶栏常驻），子路由在内容区渲染：
 * - projects                         项目列表（M1）
 * - projects/:projectId/datasets     数据集列表（M1）
 * - projects/:projectId/datasets/:datasetId/upload  上传素材（M1）
 * - projects/:projectId/datasets/:datasetId/annotate 标注工作台（M2）
 * - projects/:projectId/datasets/:datasetId/auto     自动标注（M2）
 * - projects/:projectId/review      审核台（M2）
 * - soon/:module / 兜底              未实现模块占位（沿用壳层空态）
 */

import { createRouter, createWebHistory } from 'vue-router';

import AppShell from '@/components/layout/AppShell.vue';
import LoginView from '@/views/LoginView.vue';
import ProjectListView from '@/views/ProjectListView.vue';
import DatasetListView from '@/views/DatasetListView.vue';
import UploadView from '@/views/UploadView.vue';
import AnnotateView from '@/views/AnnotateView.vue';
import AutoAnnotateView from '@/views/AutoAnnotateView.vue';
import ReviewView from '@/views/ReviewView.vue';
import ComingSoonView from '@/views/ComingSoonView.vue';
import { useAuthStore } from '@/stores/auth';

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/login' },
    { path: '/login', name: 'login', component: LoginView },
    {
      path: '/app',
      component: AppShell,
      children: [
        { path: '', redirect: { name: 'projects' } },
        { path: 'projects', name: 'projects', component: ProjectListView, meta: { nav: 'projects' } },
        {
          path: 'projects/:projectId/datasets',
          name: 'datasets',
          component: DatasetListView,
          meta: { nav: 'dataset' },
        },
        {
          path: 'projects/:projectId/datasets/:datasetId/upload',
          name: 'upload',
          component: UploadView,
          meta: { nav: 'upload' },
        },
        {
          path: 'projects/:projectId/datasets/:datasetId/annotate',
          name: 'annotate',
          component: AnnotateView,
          meta: { nav: 'annotate' },
        },
        {
          path: 'projects/:projectId/datasets/:datasetId/auto',
          name: 'auto-annotate',
          component: AutoAnnotateView,
          meta: { nav: 'autoanno' },
        },
        {
          path: 'projects/:projectId/review',
          name: 'review',
          component: ReviewView,
          meta: { nav: 'review' },
        },
        { path: 'soon/:module', name: 'coming-soon', component: ComingSoonView },
        { path: ':pathMatch(.*)*', name: 'app-fallback', component: ComingSoonView },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/login' },
  ],
});

router.beforeEach((to) => {
  const auth = useAuthStore();
  const authed = !!auth.accessToken;
  if (to.path !== '/login' && !authed) {
    return { path: '/login' };
  }
  if (to.path === '/login' && authed) {
    return { path: '/app' };
  }
  return true;
});
