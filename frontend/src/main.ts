/**
 * 应用挂载（设计 §2.2）：Pinia / vue-i18n / Router / AntD reset。
 * 主题注入在 App.vue 的 <a-config-provider :theme>（双层：tokens.css 变量 + AntD token）。
 */

import { createApp } from 'vue';
import { createPinia } from 'pinia';
import 'ant-design-vue/dist/reset.css';

import App from './App.vue';
import { router } from './router';
import i18n from './i18n';
import './styles/tokens.css';
import './styles/global.css';
import './styles/components.css';

const app = createApp(App);

app.use(createPinia());
app.use(i18n);
app.use(router);

app.mount('#app');
