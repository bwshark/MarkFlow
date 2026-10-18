/* ============================================================
   MarkFlow · shell.js
   注入：SVG sprite / 侧边导航 / 顶栏 / 主题 / 侧栏折叠
   纯字符串注入，不依赖 fetch / import，file:// 直接可用。
   ============================================================ */
(function () {
  'use strict';

  var PAGE = document.body.getAttribute('data-page') || '';

  /* ---------------- 1. SVG sprite（24×24 / stroke 1.5） ---------------- */
  var SPRITE = [
    '<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false" style="position:absolute;width:0;height:0;overflow:hidden">',

    /* 导航 */
    '<symbol id="i-grid" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.2"/></symbol>',
    '<symbol id="i-database" viewBox="0 0 24 24"><ellipse cx="12" cy="6" rx="7.5" ry="3"/><path d="M4.5 6v6c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3V6"/><path d="M4.5 12v6c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3v-6"/></symbol>',
    '<symbol id="i-folder" viewBox="0 0 24 24"><path d="M3.5 7.2c0-.94.76-1.7 1.7-1.7h3.6c.45 0 .88.18 1.2.5l1.5 1.5h7.3c.94 0 1.7.76 1.7 1.7v8.1c0 .94-.76 1.7-1.7 1.7H5.2c-.94 0-1.7-.76-1.7-1.7z"/></symbol>',
    '<symbol id="i-layers" viewBox="0 0 24 24"><path d="M12 3.5 21 8l-9 4.5L3 8z"/><path d="M3 12.5 12 17l9-4.5"/><path d="M3 16.5 12 21l9-4.5"/></symbol>',
    '<symbol id="i-tag" viewBox="0 0 24 24"><path d="M20.2 12.7 12.7 20.2a1.6 1.6 0 0 1-2.26 0L3.8 13.56a1.6 1.6 0 0 1-.47-1.13V4.8c0-.72.58-1.3 1.3-1.3h7.63c.42 0 .83.17 1.13.47l6.8 6.8a1.6 1.6 0 0 1 .01 2.23z"/><circle cx="8" cy="8" r="1.4"/></symbol>',
    '<symbol id="i-review" viewBox="0 0 24 24"><path d="M9 4.5H6.8c-.72 0-1.3.58-1.3 1.3v13.4c0 .72.58 1.3 1.3 1.3h10.4c.72 0 1.3-.58 1.3-1.3V5.8c0-.72-.58-1.3-1.3-1.3H15"/><rect x="9" y="3" width="6" height="3" rx="1"/><path d="m8.8 13.4 2.1 2.1 4.3-4.3"/></symbol>',
    '<symbol id="i-golden" viewBox="0 0 24 24"><path d="M12 3 19 6v5.4c0 4.2-2.9 7.5-7 9.6-4.1-2.1-7-5.4-7-9.6V6z"/><path d="m8.9 11.9 2.2 2.2 4-4"/></symbol>',
    '<symbol id="i-train" viewBox="0 0 24 24"><rect x="7" y="7" width="10" height="10" rx="1.5"/><rect x="10" y="10" width="4" height="4" rx=".6"/><path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"/></symbol>',
    '<symbol id="i-chart" viewBox="0 0 24 24"><path d="M4 20V4"/><path d="M4 20h16"/><path d="m7 15 3.6-4.2 3 2.4L20 6.6"/></symbol>',
    '<symbol id="i-model" viewBox="0 0 24 24"><path d="M12 3 20 7.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/></symbol>',
    '<symbol id="i-quality" viewBox="0 0 24 24"><path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 14 4-4.6"/><circle cx="12" cy="14" r="1.2"/><path d="M4 21h16"/></symbol>',
    '<symbol id="i-flywheel" viewBox="0 0 24 24"><path d="M20 12a8 8 0 0 1-13.7 5.6"/><path d="M4 12a8 8 0 0 1 13.7-5.6"/><path d="M17.7 3.2v3.4h-3.4M6.3 20.8v-3.4h3.4"/></symbol>',
    '<symbol id="i-pipeline" viewBox="0 0 24 24"><rect x="3" y="4" width="5" height="4.5" rx="1"/><rect x="16" y="4" width="5" height="4.5" rx="1"/><rect x="9.5" y="15.5" width="5" height="4.5" rx="1"/><path d="M8 6.2h8M18.5 8.5v3.2a2 2 0 0 1-2 2H14a2 2 0 0 0-2 2v-.2"/></symbol>',
    '<symbol id="i-settings" viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></symbol>',

    /* 动作 */
    '<symbol id="i-upload" viewBox="0 0 24 24"><path d="M12 15.5V4.2"/><path d="m7.8 8.2 4.2-4 4.2 4"/><path d="M4 15v3.3c0 .83.67 1.5 1.5 1.5h13c.83 0 1.5-.67 1.5-1.5V15"/></symbol>',
    '<symbol id="i-download" viewBox="0 0 24 24"><path d="M12 4v11.3"/><path d="m7.8 11.5 4.2 4 4.2-4"/><path d="M4 15v3.3c0 .83.67 1.5 1.5 1.5h13c.83 0 1.5-.67 1.5-1.5V15"/></symbol>',
    '<symbol id="i-search" viewBox="0 0 24 24"><circle cx="10.8" cy="10.8" r="6.3"/><path d="m15.5 15.5 4 4"/></symbol>',
    '<symbol id="i-filter" viewBox="0 0 24 24"><path d="M3.5 5.5h17l-6.6 7.6v5.6l-3.8 1.8v-7.4z"/></symbol>',
    '<symbol id="i-grid-view" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="7" height="7" rx="1"/><rect x="13.5" y="3.5" width="7" height="7" rx="1"/><rect x="3.5" y="13.5" width="7" height="7" rx="1"/><rect x="13.5" y="13.5" width="7" height="7" rx="1"/></symbol>',
    '<symbol id="i-list-view" viewBox="0 0 24 24"><path d="M8.5 6.5h12M8.5 12h12M8.5 17.5h12"/><circle cx="4.2" cy="6.5" r="1.1"/><circle cx="4.2" cy="12" r="1.1"/><circle cx="4.2" cy="17.5" r="1.1"/></symbol>',
    '<symbol id="i-play" viewBox="0 0 24 24"><path d="M8 5.4 18.5 12 8 18.6z"/></symbol>',
    '<symbol id="i-pause" viewBox="0 0 24 24"><path d="M9 5v14M15 5v14"/></symbol>',
    '<symbol id="i-stop" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="1.4"/></symbol>',
    '<symbol id="i-refresh" viewBox="0 0 24 24"><path d="M20 11.6A8 8 0 0 0 6.3 6.5L4 8.8"/><path d="M4 4.6v4.2h4.2"/><path d="M4 12.4a8 8 0 0 0 13.7 5.1L20 15.2"/><path d="M20 19.4v-4.2h-4.2"/></symbol>',
    '<symbol id="i-check" viewBox="0 0 24 24"><path d="m5 12.8 4.6 4.6L19 7"/></symbol>',
    '<symbol id="i-check-double" viewBox="0 0 24 24"><path d="m2.5 12.6 4.2 4.4L15 8"/><path d="m10 16.8.4.4L19.5 8"/></symbol>',
    '<symbol id="i-x" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></symbol>',
    '<symbol id="i-warn" viewBox="0 0 24 24"><path d="M12 4.2 21 19.4H3z"/><path d="M12 9.6v4.2"/><circle cx="12" cy="16.6" r=".9" fill="currentColor" stroke="none"/></symbol>',
    '<symbol id="i-info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.2"/><path d="M12 11v5.4"/><circle cx="12" cy="7.9" r=".9" fill="currentColor" stroke="none"/></symbol>',
    '<symbol id="i-lock" viewBox="0 0 24 24"><rect x="4.8" y="10.4" width="14.4" height="9.4" rx="1.6"/><path d="M8.4 10.4V7.8a3.6 3.6 0 0 1 7.2 0v2.6"/></symbol>',
    '<symbol id="i-eye" viewBox="0 0 24 24"><path d="M2.6 12S6 6.4 12 6.4 21.4 12 21.4 12 18 17.6 12 17.6 2.6 12 2.6 12z"/><circle cx="12" cy="12" r="2.6"/></symbol>',
    '<symbol id="i-eye-off" viewBox="0 0 24 24"><path d="M9.4 5.3A8.9 8.9 0 0 1 12 5c6 0 9.4 7 9.4 7a16 16 0 0 1-2.8 3.6"/><path d="M6.2 7.6A16.7 16.7 0 0 0 2.6 12s3.4 7 9.4 7c1.5 0 2.8-.4 4-1"/><path d="M3.5 3.5l17 17"/></symbol>',
    '<symbol id="i-sum" viewBox="0 0 24 24"><path d="M6 4.5h12l-6 7.5 6 7.5H6"/></symbol>',
    '<symbol id="i-copy" viewBox="0 0 24 24"><rect x="8.6" y="8.6" width="11" height="11" rx="1.6"/><path d="M15.4 8.6V5.9c0-.8-.65-1.45-1.45-1.45H5.9c-.8 0-1.45.65-1.45 1.45v8.05c0 .8.65 1.45 1.45 1.45h2.7"/></symbol>',
    '<symbol id="i-trash" viewBox="0 0 24 24"><path d="M4.5 6.8h15"/><path d="M9.2 6.8V5c0-.6.5-1.1 1.1-1.1h3.4c.6 0 1.1.5 1.1 1.1v1.8"/><path d="M6.4 6.8 7.3 19c.05.6.55 1.05 1.15 1.05h7.1c.6 0 1.1-.45 1.15-1.05l.9-12.2"/></symbol>',
    '<symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>',
    '<symbol id="i-minus" viewBox="0 0 24 24"><path d="M5 12h14"/></symbol>',
    '<symbol id="i-sort" viewBox="0 0 24 24"><path d="M7 4.5v15M7 4.5 4 8M7 4.5 10 8"/><path d="M17 19.5v-15M17 19.5 14 16M17 19.5 20 16"/></symbol>',
    '<symbol id="i-lightning" viewBox="0 0 24 24"><path d="M13.4 2.8 4.8 13.6h5.6l-.8 7.6 8.6-10.8h-5.6z"/></symbol>',
    '<symbol id="i-expand" viewBox="0 0 24 24"><path d="M9.5 4.5H4.5v5M14.5 4.5h5v5M9.5 19.5H4.5v-5M14.5 19.5h5v-5"/></symbol>',
    '<symbol id="i-collapse" viewBox="0 0 24 24"><path d="M4 6h16M4 12h9M4 18h16"/><path d="m16 9.5 3 2.5-3 2.5"/></symbol>',
    '<symbol id="i-arrow-left" viewBox="0 0 24 24"><path d="M19 12H5"/><path d="m10.4 6.6-5.4 5.4 5.4 5.4"/></symbol>',
    '<symbol id="i-arrow-right" viewBox="0 0 24 24"><path d="M5 12h14"/><path d="m13.6 6.6 5.4 5.4-5.4 5.4"/></symbol>',
    '<symbol id="i-chevron-down" viewBox="0 0 24 24"><path d="m6.5 9.5 5.5 5.5 5.5-5.5"/></symbol>',
    '<symbol id="i-chevron-right" viewBox="0 0 24 24"><path d="m9.5 6.5 5.5 5.5-5.5 5.5"/></symbol>',
    '<symbol id="i-user" viewBox="0 0 24 24"><circle cx="12" cy="8.4" r="3.9"/><path d="M4.6 20.2c.7-3.6 3.7-5.6 7.4-5.6s6.7 2 7.4 5.6"/></symbol>',
    '<symbol id="i-bell" viewBox="0 0 24 24"><path d="M18.2 15.6V10a6.2 6.2 0 0 0-12.4 0v5.6L4 18.2h16z"/><path d="M9.8 18.2a2.2 2.2 0 0 0 4.4 0"/></symbol>',
    '<symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M18.5 5.5l-1.7 1.7M7.2 16.8l-1.7 1.7"/></symbol>',
    '<symbol id="i-moon" viewBox="0 0 24 24"><path d="M20 14.4A8.4 8.4 0 0 1 9.6 4 8.4 8.4 0 1 0 20 14.4z"/></symbol>',
    '<symbol id="i-globe" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.4"/><path d="M3.6 12h16.8"/><path d="M12 3.6c2.1 2.3 3.2 5.3 3.2 8.4S14.1 18.1 12 20.4C9.9 18.1 8.8 15.1 8.8 12S9.9 5.9 12 3.6z"/></symbol>',

    /* 画布工具 */
    '<symbol id="i-cursor" viewBox="0 0 24 24"><path d="M5.5 3.5 17 12.2l-5.1.5-2.2 4.9z"/><path d="M12.6 13.2 17.4 19"/></symbol>',
    '<symbol id="i-hand" viewBox="0 0 24 24"><path d="M8.4 11.4V5.6a1.5 1.5 0 0 1 3 0v5.2"/><path d="M11.4 10.8V4.4a1.5 1.5 0 0 1 3 0v6.4"/><path d="M14.4 11V6.4a1.5 1.5 0 0 1 3 0v8.4c0 3.5-2.3 6.2-5.8 6.2-2.4 0-4-1.1-5.3-3l-2-3.2a1.5 1.5 0 0 1 2.4-1.8l1.7 1.9"/></symbol>',
    '<symbol id="i-rect" viewBox="0 0 24 24"><rect x="3.8" y="5.8" width="16.4" height="12.4" rx="1.2"/></symbol>',
    '<symbol id="i-poly" viewBox="0 0 24 24"><path d="m12 3.6 7.6 5.5-2.9 8.9H7.3L4.4 9.1z"/><circle cx="12" cy="3.6" r="1.3" fill="currentColor" stroke="none"/></symbol>',
    '<symbol id="i-brush" viewBox="0 0 24 24"><path d="M15.8 4.6 19.4 8.2 10.8 16.8l-4.4 1.4 1.4-4.4z"/><path d="M4 20.2c1.6.6 3.2-.2 3.6-1.8"/></symbol>',
    '<symbol id="i-nms" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="12" height="12" rx="1.2"/><rect x="8.5" y="8.5" width="12" height="12" rx="1.2"/><path d="m17.4 3.4 3.2 3.2" /></symbol>',
    '<symbol id="i-target" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.2"/><circle cx="12" cy="12" r="3.4"/><path d="M12 1.8v3.2M12 19v3.2M1.8 12h3.2M19 12h3.2"/></symbol>',
    '<symbol id="i-scan" viewBox="0 0 24 24"><path d="M3.5 8V5.2c0-.94.76-1.7 1.7-1.7H8M16 3.5h2.8c.94 0 1.7.76 1.7 1.7V8M20.5 16v2.8c0 .94-.76 1.7-1.7 1.7H16M8 20.5H5.2c-.94 0-1.7-.76-1.7-1.7V16"/><path d="m8.2 14.6 2.6-3.9 2.3 2.1 2.7-3.6"/></symbol>',
    '<symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.2"/><path d="M12 7.4V12l3.2 2"/></symbol>',
    '<symbol id="i-dot-grid" viewBox="0 0 24 24"><circle cx="6" cy="6" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="6" r="1.2" fill="currentColor" stroke="none"/><circle cx="18" cy="6" r="1.2" fill="currentColor" stroke="none"/><circle cx="6" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="6" cy="18" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="18" r="1.2" fill="currentColor" stroke="none"/><circle cx="18" cy="18" r="1.2" fill="currentColor" stroke="none"/></symbol>',
    '<symbol id="i-slash" viewBox="0 0 24 24"><path d="M7 19 17 5"/></symbol>',
    '<symbol id="i-arrow-down" viewBox="0 0 24 24"><path d="M12 4.5v15"/><path d="m6.5 14 5.5 5.5 5.5-5.5"/></symbol>',
    '<symbol id="i-compare" viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="14" rx="1.8"/><path d="M12 5v14"/><path d="m9.2 9.6-2.1 2.4 2.1 2.4"/><path d="m14.8 9.6 2.1 2.4-2.1 2.4"/></symbol>',
    '<symbol id="i-double-circle" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.2"/><circle cx="12" cy="12" r="3.2"/></symbol>',

    /* 第二批页面（项目/文件/上传/血缘/自动标注/视频/模型/实验/用户） */
    '<symbol id="i-project" viewBox="0 0 24 24"><path d="M3.6 7.4a1.8 1.8 0 0 1 1.8-1.8h3.4l1.8 2.2h7.8a1.8 1.8 0 0 1 1.8 1.8v7.6a1.8 1.8 0 0 1-1.8 1.8H5.4a1.8 1.8 0 0 1-1.8-1.8z"/><path d="M3.6 11.4h16.8"/></symbol>',
    '<symbol id="i-file" viewBox="0 0 24 24"><path d="M13.6 3.6H7.4a1.8 1.8 0 0 0-1.8 1.8v13.2a1.8 1.8 0 0 0 1.8 1.8h9.2a1.8 1.8 0 0 0 1.8-1.8V8.4z"/><path d="M13.4 3.8V8.6h4.8"/></symbol>',
    '<symbol id="i-video" viewBox="0 0 24 24"><rect x="3.4" y="6.4" width="12.6" height="11.2" rx="1.6"/><path d="m16 12.2 4.6-2.8v5.6z"/></symbol>',
    '<symbol id="i-film" viewBox="0 0 24 24"><rect x="3.4" y="5.4" width="17.2" height="13.2" rx="1.8"/><path d="M7.6 5.4v13.2M16.4 5.4v13.2M3.4 12h17.2"/></symbol>',
    '<symbol id="i-wand" viewBox="0 0 24 24"><path d="M4 20 15.4 8.6"/><path d="M17.6 3.6v3.2M15.9 5.2h3.4M6.6 4.2v2.2M5.5 5.3h2.2M18.6 14.4v2.2M17.5 15.5h2.2"/></symbol>',
    '<symbol id="i-flask" viewBox="0 0 24 24"><path d="M9.4 3.6h5.2M10.4 3.6v5.2L5.2 18a2 2 0 0 0 1.8 3h10a2 2 0 0 0 1.8-3l-5.2-9.2V3.6"/><path d="M7.4 14.6h9.2"/></symbol>',
    '<symbol id="i-users" viewBox="0 0 24 24"><circle cx="9.2" cy="8.2" r="3.4"/><path d="M3.2 20c.7-3.2 3-5 6-5s5.3 1.8 6 5"/><path d="M15.4 5.6a3.4 3.4 0 0 1 0 6.6M17.4 15.2c2.2.6 3.7 2.4 4.2 4.8"/></symbol>',
    '<symbol id="i-shield" viewBox="0 0 24 24"><path d="M12 3.4 5 6v5.6c0 4.4 3 8.4 7 9.4 4-1 7-5 7-9.4V6z"/><path d="m9.2 12 2 2 3.6-3.8"/></symbol>',
    '<symbol id="i-git" viewBox="0 0 24 24"><circle cx="6.4" cy="6.4" r="2.4"/><circle cx="6.4" cy="17.6" r="2.4"/><circle cx="17.6" cy="6.4" r="2.4"/><path d="M6.4 8.8v6.4M8.8 6.4h4.4a2.4 2.4 0 0 1 2.4 2.4v0"/><path d="M17.6 8.8v2.4a2.4 2.4 0 0 1-2.4 2.4H8.8"/></symbol>',
    '</svg>'
  ].join('');

  document.body.insertAdjacentHTML('afterbegin', SPRITE);

  var ico = function (id, cls) {
    return '<svg class="ico ' + (cls || '') + '" aria-hidden="true"><use href="#' + id + '"></use></svg>';
  };

  /* ---------------- 2. 导航数据 ---------------- */
  var NAV = [
    {
      group: '工作区', items: [
        { id: 'cockpit', label: '总览', icon: 'i-grid', href: 'index.html' }
      ]
    },
    {
      group: '项目', items: [
        { id: 'projects', label: '项目', icon: 'i-project', href: 'projects.html' }
      ]
    },
    {
      group: '数据', items: [
        { id: 'dataset', label: '数据集', icon: 'i-database', href: 'dataset.html' },
        { id: 'files', label: '文件管理', icon: 'i-folder', href: 'files.html' },
        { id: 'upload', label: '上传管理', icon: 'i-upload', href: 'upload.html' },
        { id: 'lineage', label: '快照与血缘', icon: 'i-layers', href: 'lineage.html' }
      ]
    },
    {
      group: '标注', items: [
        { id: 'autoanno', label: '自动标注', icon: 'i-wand', href: 'auto-annotate.html' },
        { id: 'annotate', label: '标注工作台', icon: 'i-tag', href: 'annotate.html' },
        { id: 'video', label: '视频标注', icon: 'i-video', href: 'video.html' },
        { id: 'review', label: '审核台', icon: 'i-review', href: 'review.html', count: '47', tone: 'danger' }
      ]
    },
    {
      group: '训练与评估', items: [
        { id: 'train', label: '训练队列', icon: 'i-train', href: 'train.html', run: '1' },
        { id: 'eval', label: '评估报告', icon: 'i-chart', href: 'eval.html' },
        { id: 'models', label: '模型版本', icon: 'i-model', href: 'models.html' },
        { id: 'experiments', label: '实验记录', icon: 'i-flask', href: 'experiments.html' }
      ]
    },
    {
      group: '质量', items: [
        { id: 'quality', label: '质量看板', icon: 'i-quality', href: 'quality.html' },
        { id: 'golden', label: '金标准集', icon: 'i-golden', href: 'golden.html' }
      ]
    },
    {
      group: '飞轮', items: [
        { id: 'flywheel', label: '推荐清单', icon: 'i-flywheel', href: 'flywheel.html', count: '314' }
      ]
    },
    {
      group: '流水线', items: [
        { id: 'pipeline', label: '一键流水线', icon: 'i-pipeline', href: 'pipeline.html' }
      ]
    },
    {
      group: '设置', items: [
        { id: 'users', label: '用户成员', icon: 'i-users', href: 'users.html' },
        { id: 'roles', label: '用户角色', icon: 'i-shield', href: 'roles.html' },
        { id: 'settings', label: '系统设置', icon: 'i-settings', href: 'settings.html' }
      ]
    }
  ];

  var CRUMBS = {
    cockpit: { section: '工作区', page: '总览' },
    projects: { section: '项目', page: '项目列表' },
    projectnew: { section: '项目', page: '新建项目向导' },
    dataset: { section: '数据', page: '数据集详情' },
    files: { section: '数据', page: '文件管理' },
    upload: { section: '数据', page: '上传管理' },
    lineage: { section: '数据', page: '快照与血缘' },
    autoanno: { section: '标注', page: '自动标注' },
    annotate: { section: '标注', page: '标注工作台' },
    video: { section: '标注', page: '视频标注' },
    review: { section: '标注', page: '审核台' },
    train: { section: '训练与评估', page: '训练队列' },
    eval: { section: '训练与评估', page: '评估报告' },
    models: { section: '训练与评估', page: '模型版本' },
    experiments: { section: '训练与评估', page: '实验记录' },
    quality: { section: '质量', page: '质量看板' },
    golden: { section: '质量', page: '金标准集' },
    flywheel: { section: '飞轮', page: '推荐清单' },
    pipeline: { section: '流水线', page: '一键流水线' },
    users: { section: '设置', page: '用户成员' },
    roles: { section: '设置', page: '用户角色' },
    settings: { section: '设置', page: '系统设置' }
  };

  /* ---------------- 3. 侧边导航 ---------------- */
  function navItem(it) {
    var cls = 'nav-item';
    var tail = '';
    var attrs = '';

    if (it.id && it.id === PAGE) cls += ' is-active';
    if (it.soon) { cls += ' is-disabled'; attrs = ' aria-disabled="true"'; }

    if (it.count) tail += '<span class="nav-chip' + (it.tone ? ' nav-chip--' + it.tone : '') + '">' + it.count + '</span>';
    if (it.run) tail += '<span class="nav-chip nav-chip--run"><i class="dot dot--running"></i>' + it.run + '</span>';

    var inner = ico(it.icon, 'nav-ico') + '<span class="nav-label">' + it.label + '</span>' + tail;

    if (it.soon) return '<span class="' + cls + '"' + attrs + ' title="' + it.label + ' · ' + it.soon + '（第二迭代，尚未开放）">' + inner + '</span>';

    var pending = it.pending ? ' data-pending="1"' : '';
    var href = it.pending ? '#' : it.href;
    return '<a class="' + cls + '" href="' + href + '"' + pending + '>' + inner + '</a>';
  }

  var sidebarHTML =
    '<div class="sidebar__brand">' +
    '<a class="brand-mark" href="index.html" title="MarkFlow 总览">' +
    '<svg viewBox="0 0 24 24" aria-hidden="true" class="brand-svg"><path d="M3.5 8V5.2c0-.94.76-1.7 1.7-1.7H8M16 3.5h2.8c.94 0 1.7.76 1.7 1.7V8M20.5 16v2.8c0 .94-.76 1.7-1.7 1.7H16M8 20.5H5.2c-.94 0-1.7-.76-1.7-1.7V16"/><path d="M7.4 15.2c1.3-2.6 2.6-2.6 3.9 0s2.6 2.6 3.9 0"/></svg>' +
    '</a>' +
    '<div class="brand-copy"><b>MarkFlow</b><span>智能标注与训练</span></div>' +
    '<button class="icon-btn icon-btn--sm sidebar-collapse focus-ring" id="sidebarCollapse" title="折叠侧栏" aria-label="折叠侧栏">' + ico('i-collapse') + '</button>' +
    '</div>' +
    '<a class="proj-switch focus-ring" href="dataset.html">' +
    '<span class="proj-name">畜牧-牛只检测</span>' +
    '<span class="type-badge type-badge--detection">detection</span>' +
    ico('i-chevron-down', 'proj-caret') +
    '<span class="proj-meta num">8,420 样本 · v12</span>' +
    '</a>' +
    '<nav class="nav-scroll" aria-label="主导航">' +
    NAV.map(function (g) {
      return '<div class="nav-group"><div class="nav-group__title">' + g.group + '</div>' +
        g.items.map(navItem).join('') + '</div>';
    }).join('') +
    '</nav>' +
    '<div class="sidebar__foot">' +
    '<div class="gpu-card" title="GPU: RTX 4090 · 已用 9.2 / 12 GB">' +
    '<div class="gpu-row"><span class="gpu-name">RTX 4090</span><span class="gpu-num num">9.2 / 12 GB</span></div>' +
    '<div class="gpu-bar"><i style="width:76.6%"></i></div>' +
    '</div>' +
    '<div class="sse-line"><i class="dot dot--success"></i><span>SSE 已连接</span><span class="num sse-lat">21:44:03</span></div>' +
    '<div class="user-row">' +
    '<span class="avatar avatar--32">LQ</span>' +
    '<span class="user-copy"><b>林清越</b><span>标注员 · 质量工程师</span></span>' +
    ico('i-chevron-down', 'user-caret') +
    '</div>' +
    '</div>';

  var sidebarEl = document.getElementById('sidebar');
  if (sidebarEl) sidebarEl.innerHTML = sidebarHTML;

  /* ---------------- 4. 顶栏 ---------------- */
  function topbarHTML() {
    var c = CRUMBS[PAGE] || { section: '工作区', page: '总览' };
    return '<header class="topbar">' +
      '<div class="crumbs">' +
      '<span class="crumb-root">畜牧-牛只检测</span>' +
      '<span class="crumb-sep">/</span><span>' + c.section + '</span>' +
      '<span class="crumb-sep">/</span><span class="crumb-cur">' + c.page + '</span>' +
      '<span class="crumbs-divider"></span>' +
      '<span class="ctx-chip">' + ico('i-database', 'ico--14') + '现场采集-v3</span>' +
      '</div>' +
      '<div class="topbar-right">' +
      '<span class="sse-pill"><i class="dot dot--success"></i>SSE</span>' +
      '<a class="train-chip" href="train.html" title="查看训练队列">' +
      '<svg class="ring ring--18" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="16" class="ring-bg"/><circle cx="20" cy="20" r="16" class="ring-fg" stroke-dasharray="100.5" stroke-dashoffset="35.7"/></svg>' +
      '<span class="train-chip__name">v11m</span><span class="train-chip__meta num">ep 64/100</span>' +
      '</a>' +
      '<button class="icon-btn focus-ring" id="themeToggle" title="切换明暗主题" aria-label="切换主题">' + ico('i-sun') + '</button>' +
      '<div class="seg seg--xs" role="group" aria-label="语言">' +
      '<button class="seg__btn is-active focus-ring" type="button">中</button>' +
      '<button class="seg__btn focus-ring" type="button">EN</button>' +
      '</div>' +
      '<button class="icon-btn icon-btn--bell focus-ring" title="通知 · 2 条未读" aria-label="通知">' + ico('i-bell') + '<i class="bell-dot"></i></button>' +
      '<span class="avatar avatar--24" title="林清越">LQ</span>' +
      '</div>' +
      '</header>';
  }

  var mainEl = document.querySelector('.main');
  if (mainEl && PAGE !== 'login') mainEl.insertAdjacentHTML('afterbegin', topbarHTML());

  /* ---------------- 5. 主题 / 折叠 / 占位链接 ---------------- */
  function setTheme(t) {
    document.documentElement.setAttribute('data-theme', t);
    var btn = document.getElementById('themeToggle');
    if (btn) btn.innerHTML = '<svg class="ico" aria-hidden="true"><use href="#' + (t === 'dark' ? 'i-sun' : 'i-moon') + '"></use></svg>';
    try { localStorage.setItem('mf-theme', t); } catch (e) { }
  }
  setTheme(document.documentElement.getAttribute('data-theme') || 'dark');

  var toggle = document.getElementById('themeToggle');
  if (toggle) {
    toggle.addEventListener('click', function () {
      setTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
    });
  }

  var collapseBtn = document.getElementById('sidebarCollapse');
  var appEl = document.querySelector('.app');
  try {
    if (localStorage.getItem('mf-nav') === 'collapsed' && appEl) appEl.classList.add('is-collapsed');
  } catch (e) { }
  if (collapseBtn && appEl) {
    collapseBtn.addEventListener('click', function () {
      appEl.classList.toggle('is-collapsed');
      try { localStorage.setItem('mf-nav', appEl.classList.contains('is-collapsed') ? 'collapsed' : 'open'); } catch (e) { }
    });
  }

  /* 未构建页面：不跳转、不报错 */
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('[data-pending]') : null;
    if (a) e.preventDefault();

    /* 视觉开关：.switch / .check / .radio-row / .chip / .role-seg */
    var sw = e.target.closest ? e.target.closest('.switch, .check') : null;
    if (sw) sw.classList.toggle('is-on');

    var radio = e.target.closest ? e.target.closest('.radio-row') : null;
    if (radio && radio.parentNode) {
      Array.prototype.forEach.call(radio.parentNode.querySelectorAll('.radio-row'), function (r) {
        r.classList.remove('is-on');
      });
      radio.classList.add('is-on');
    }

    var roleBtn = e.target.closest ? e.target.closest('.role-seg button') : null;
    if (roleBtn) {
      Array.prototype.forEach.call(roleBtn.parentNode.querySelectorAll('button'), function (b) {
        b.classList.remove('is-active');
      });
      roleBtn.classList.add('is-active');
    }

    var chip = e.target.closest ? e.target.closest('.filter-chips .chip') : null;
    if (chip) chip.classList.toggle('is-active');
  });

  /* 语言分段（仅视觉态） */
  document.querySelectorAll('.seg__btn').forEach(function (b) {
    b.addEventListener('click', function () {
      b.parentNode.querySelectorAll('.seg__btn').forEach(function (x) { x.classList.remove('is-active'); });
      b.classList.add('is-active');
    });
  });
})();
