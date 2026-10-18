/**
 * 标注版本 diff → 前后两版可渲染集合（审核台专用，纯函数、无 DOM 依赖）。
 *
 * 后端 `annotation_history.diff_json` 只记录**增量**：
 *  - `added[i]`    = 变更后快照
 *  - `removed[i]`  = 变更前快照
 *  - `modified[i]` = `{ id, before, after }`
 *
 * 审核台要「提交版 vs 上一版」对照，因此需要把增量还原成两份完整集合：
 *  提交版(after)  = 当前标注；被 added / modified 命中的打上差异标记
 *  上一版(before) = 当前标注剔掉 added、modified 换成 before 快照，再补回 removed
 *
 * 差异编码遵循设计铁律的第三条：状态语义唯一且色 + 形状双编码
 * （新增/删除/修改各有独立色相，且删除用虚线、修改用点线，不依赖颜色单一维度）。
 */

import type { ShapeType } from '@/api/annotations';

export type DiffKind = 'added' | 'removed' | 'modified' | 'same';

/** 归一化几何：box=[xc,yc,w,h]；polygon=[[x,y],...]。 */
export type DiffGeometry = number[] | number[][];

/** 留痕快照（与后端 `_snapshot()` 返回结构一致）。 */
export interface DiffSnapshot {
  id: number;
  category_id: number;
  shape_type: ShapeType | string;
  geometry: DiffGeometry;
  hidden?: boolean;
  confidence?: number | null;
  source?: string;
}

/** 待渲染的标注项（当前标注或留痕快照 + 差异类别）。 */
export interface DiffEntry {
  /** 标注 ID（跨版本稳定，用于定位与选中）。 */
  refId: number;
  kind: DiffKind;
  categoryId: number;
  shapeType: ShapeType;
  geometry: DiffGeometry;
  confidence: number | null;
  source: string;
  hidden: boolean;
}

export interface DiffCounts {
  added: number;
  removed: number;
  modified: number;
}

export interface DiffSides {
  before: DiffEntry[];
  after: DiffEntry[];
  counts: DiffCounts;
  /** 总变更条数（added + removed + modified）。 */
  total: number;
}

/** 前端标注项 → 统一 DiffEntry 形状。 */
interface AnnotationLike {
  id: number;
  category_id: number;
  shape_type: ShapeType | string;
  geometry: DiffGeometry;
  confidence: number | null;
  source: string;
  hidden: boolean;
}

export const EMPTY_SIDES: DiffSides = {
  before: [],
  after: [],
  counts: { added: 0, removed: 0, modified: 0 },
  total: 0,
};

function normalizeShapeType(value: string): ShapeType {
  if (value === 'polygon' || value === 'mask' || value === 'track' || value === 'box') {
    return value;
  }
  return 'box';
}

function entryFromSnapshot(snapshot: DiffSnapshot, kind: DiffKind): DiffEntry {
  return {
    refId: snapshot.id,
    kind,
    categoryId: snapshot.category_id,
    shapeType: normalizeShapeType(String(snapshot.shape_type)),
    geometry: snapshot.geometry,
    confidence: snapshot.confidence ?? null,
    source: snapshot.source ?? 'manual',
    hidden: Boolean(snapshot.hidden),
  };
}

function entryFromAnnotation(annotation: AnnotationLike, kind: DiffKind): DiffEntry {
  return {
    refId: annotation.id,
    kind,
    categoryId: annotation.category_id,
    shapeType: normalizeShapeType(String(annotation.shape_type)),
    geometry: annotation.geometry,
    confidence: annotation.confidence ?? null,
    source: annotation.source,
    hidden: Boolean(annotation.hidden),
  };
}

/**
 * 增量 diff + 当前标注 → 前后两版完整集合。
 *
 * @param annotations 当前（最新）标注列表，即「提交版」
 * @param added       diff.added（原始 JSON 项）
 * @param removed     diff.removed
 * @param modified    diff.modified（`{id, before, after}`）
 */
export function buildDiffSides(
  annotations: AnnotationLike[],
  added: Array<Record<string, unknown>> = [],
  removed: Array<Record<string, unknown>> = [],
  modified: Array<Record<string, unknown>> = [],
): DiffSides {
  const addedIds = new Set<number>();
  for (const item of added) {
    const id = Number(item.id);
    if (Number.isFinite(id)) addedIds.add(id);
  }

  const beforeOf = new Map<number, DiffSnapshot>();
  for (const item of modified) {
    const id = Number(item.id);
    const before = item.before as DiffSnapshot | undefined;
    if (Number.isFinite(id) && before) beforeOf.set(id, before);
  }

  const after: DiffEntry[] = annotations.map((annotation) => {
    if (addedIds.has(annotation.id)) return entryFromAnnotation(annotation, 'added');
    if (beforeOf.has(annotation.id)) return entryFromAnnotation(annotation, 'modified');
    return entryFromAnnotation(annotation, 'same');
  });

  const before: DiffEntry[] = [];
  for (const annotation of annotations) {
    if (addedIds.has(annotation.id)) continue;
    const previous = beforeOf.get(annotation.id);
    before.push(
      previous ? entryFromSnapshot(previous, 'modified') : entryFromAnnotation(annotation, 'same'),
    );
  }
  for (const item of removed) {
    const snapshot = item as unknown as DiffSnapshot;
    if (!Number.isFinite(Number(snapshot.id))) continue;
    before.push(entryFromSnapshot(snapshot, 'removed'));
  }

  const counts: DiffCounts = {
    added: after.filter((item) => item.kind === 'added').length,
    removed: before.filter((item) => item.kind === 'removed').length,
    modified: after.filter((item) => item.kind === 'modified').length,
  };

  return { before, after, counts, total: counts.added + counts.removed + counts.modified };
}

/** 类别变化文案（修改项用）：`calf → cattle`；未变则返回 null。 */
export function describeCategoryChange(
  beforeCategoryId: number | undefined,
  afterCategoryId: number,
  nameOf: (id: number) => string,
): string | null {
  if (beforeCategoryId == null || beforeCategoryId === afterCategoryId) return null;
  return `${nameOf(beforeCategoryId)} → ${nameOf(afterCategoryId)}`;
}
