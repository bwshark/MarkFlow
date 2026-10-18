#!/usr/bin/env bash
# ============================================================
# MarkFlow 存储分层目录初始化（设计 §1.2 / §2.3）
# 目录约定与 backend/app/storage/layout.py（T03 落地）保持一致：
#   projects/   项目素材（按 project_id 分目录）
#   datasets/   数据集图片与标注 JSON 落盘
#   uploads/    分片上传会话（upload_id/meta.json + parts/）
#   weights/    模型权重缓存（modelscope/ 与 hf/ 两个镜像源子目录）
#   training/   训练产物（M3）
# 用法：
#   bash deploy/scripts/init-storage.sh [storage_root]
# 默认 storage_root = <repo>/backend/storage（可用环境变量 MARKFLOW_STORAGE_ROOT 覆盖）
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
STORAGE_ROOT="${1:-${MARKFLOW_STORAGE_ROOT:-$REPO_ROOT/backend/storage}}"

SUBDIRS=(projects datasets uploads weights training)
WEIGHT_SOURCES=(modelscope hf)

mkdir -p "$STORAGE_ROOT"
for dir in "${SUBDIRS[@]}"; do
  mkdir -p "$STORAGE_ROOT/$dir"
  touch "$STORAGE_ROOT/$dir/.gitkeep"
done
for source in "${WEIGHT_SOURCES[@]}"; do
  mkdir -p "$STORAGE_ROOT/weights/$source"
  touch "$STORAGE_ROOT/weights/$source/.gitkeep"
done

echo "storage 初始化完成: $STORAGE_ROOT"
echo "  ${SUBDIRS[*]}"
echo "  weights/${WEIGHT_SOURCES[*]}"
