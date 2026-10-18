/** 审核台 diff 还原单测：增量 → 前后两版完整集合。 */

import { describe, expect, it } from 'vitest';

import { buildDiffSides, describeCategoryChange, type DiffSnapshot } from '../annotation-diff';

const ann = (id: number, categoryId: number, box: number[], confidence: number | null = null) => ({
  id,
  category_id: categoryId,
  shape_type: 'box' as const,
  geometry: box,
  confidence,
  source: 'vlm_rex',
  hidden: false,
});

const snap = (id: number, categoryId: number, box: number[], confidence: number | null = 0.5) =>
  ({
    id,
    category_id: categoryId,
    shape_type: 'box',
    geometry: box,
    confidence,
    source: 'vlm_rex',
    hidden: false,
  }) satisfies DiffSnapshot;

describe('buildDiffSides', () => {
  it('无 diff 时前后一致且无变更', () => {
    const sides = buildDiffSides([ann(1, 10, [0.5, 0.5, 0.2, 0.2])]);
    expect(sides.after).toHaveLength(1);
    expect(sides.before).toHaveLength(1);
    expect(sides.after[0].kind).toBe('same');
    expect(sides.before[0].kind).toBe('same');
    expect(sides.total).toBe(0);
  });

  it('新增项只出现在提交版', () => {
    const sides = buildDiffSides(
      [ann(1, 10, [0.5, 0.5, 0.2, 0.2]), ann(2, 11, [0.2, 0.2, 0.1, 0.1], 0.94)],
      [snap(2, 11, [0.2, 0.2, 0.1, 0.1], 0.94)] as never,
    );
    expect(sides.after.map((item) => item.refId)).toEqual([1, 2]);
    expect(sides.after[1].kind).toBe('added');
    expect(sides.before.map((item) => item.refId)).toEqual([1]);
    expect(sides.counts.added).toBe(1);
  });

  it('删除项只出现在上一版', () => {
    const sides = buildDiffSides(
      [ann(1, 10, [0.5, 0.5, 0.2, 0.2])],
      [],
      [snap(9, 12, [0.8, 0.8, 0.1, 0.1], 0.32)] as never,
    );
    expect(sides.after.map((item) => item.refId)).toEqual([1]);
    expect(sides.before.map((item) => item.refId)).toEqual([1, 9]);
    expect(sides.before[1].kind).toBe('removed');
    expect(sides.before[1].confidence).toBe(0.32);
    expect(sides.counts.removed).toBe(1);
  });

  it('修改项在上一版用 before 快照、提交版用当前值', () => {
    const sides = buildDiffSides(
      [ann(1, 10, [0.3, 0.3, 0.2, 0.2], 0.61)],
      [],
      [],
      [{ id: 1, before: snap(1, 11, [0.25, 0.25, 0.2, 0.2], 0.61), after: snap(1, 10, [0.3, 0.3, 0.2, 0.2], 0.61) }] as never,
    );
    expect(sides.after[0].kind).toBe('modified');
    expect(sides.after[0].categoryId).toBe(10);
    expect(sides.after[0].geometry).toEqual([0.3, 0.3, 0.2, 0.2]);
    expect(sides.before[0].kind).toBe('modified');
    expect(sides.before[0].categoryId).toBe(11);
    expect(sides.before[0].geometry).toEqual([0.25, 0.25, 0.2, 0.2]);
    expect(sides.counts.modified).toBe(1);
  });

  it('增删改混合时总数为三者之和', () => {
    const sides = buildDiffSides(
      [ann(1, 10, [0.5, 0.5, 0.2, 0.2]), ann(2, 11, [0.1, 0.1, 0.1, 0.1]), ann(3, 12, [0.4, 0.4, 0.1, 0.1])],
      [snap(3, 12, [0.4, 0.4, 0.1, 0.1])] as never,
      [snap(7, 13, [0.9, 0.9, 0.05, 0.05])] as never,
      [{ id: 1, before: snap(1, 10, [0.45, 0.45, 0.2, 0.2]), after: snap(1, 10, [0.5, 0.5, 0.2, 0.2]) }] as never,
    );
    expect(sides.counts).toEqual({ added: 1, removed: 1, modified: 1 });
    expect(sides.total).toBe(3);
    expect(sides.after).toHaveLength(3);
    expect(sides.before).toHaveLength(3);
  });

  it('非法留痕项被忽略（不产生幽灵形状）', () => {
    const sides = buildDiffSides([ann(1, 10, [0.5, 0.5, 0.2, 0.2])], [], [{ foo: 'bar' }]);
    expect(sides.before).toHaveLength(1);
    expect(sides.counts.removed).toBe(0);
  });
});

describe('describeCategoryChange', () => {
  const nameOf = (id: number) => ({ 10: 'cattle', 11: 'calf' })[id] ?? `#${id}`;

  it('类别变化时给出前后名称', () => {
    expect(describeCategoryChange(11, 10, nameOf)).toBe('calf → cattle');
  });

  it('类别未变返回 null', () => {
    expect(describeCategoryChange(10, 10, nameOf)).toBeNull();
    expect(describeCategoryChange(undefined, 10, nameOf)).toBeNull();
  });
});
