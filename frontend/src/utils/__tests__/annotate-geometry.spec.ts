/**
 * 标注几何换算单测（纯函数，node 环境，无需 DOM）。
 *
 * 重点回归：后端归一化 ↔ 画布像素的双向换算必须无损，
 * 且置信度线型严格按设计铁律分档（实线 / 虚线 / 虚线+斜纹）。
 */

import { describe, expect, it } from 'vitest';

import {
  boxFromCoor,
  clamp01,
  confidenceStyle,
  coorFromBox,
  coorFromPolygon,
  hexToRgba,
  polygonFromCoor,
} from '../annotate-geometry';

const W = 1280;
const H = 800;

describe('box 换算', () => {
  it('归一化 → 像素 → 归一化 往返一致', () => {
    const box: [number, number, number, number] = [0.5, 0.4, 0.25, 0.3];
    const coor = coorFromBox(box, W, H);
    const rounded = coor.map(([x, y]) => [Math.round(x), Math.round(y)]);
    expect(rounded).toEqual([
      [480, 200],
      [800, 440],
    ]);
    const back = boxFromCoor(coor, W, H);
    expect(back).not.toBeNull();
    expect(back![0]).toBeCloseTo(box[0], 5);
    expect(back![1]).toBeCloseTo(box[1], 5);
    expect(back![2]).toBeCloseTo(box[2], 5);
    expect(back![3]).toBeCloseTo(box[3], 5);
  });

  it('反向拖拽（右下 → 左上）仍得到同一框', () => {
    const forward = coorFromBox([0.5, 0.5, 0.2, 0.2], W, H);
    const reversed: typeof forward = [forward[1], forward[0]];
    expect(boxFromCoor(reversed, W, H)).toEqual(boxFromCoor(forward, W, H));
  });

  it('退化框（零宽/零高）返回 null，避免落库脏数据', () => {
    expect(boxFromCoor([[10, 10], [10, 100]], W, H)).toBeNull();
    expect(boxFromCoor([[10, 10], [10, 10]], W, H)).toBeNull();
    expect(boxFromCoor([[10, 10]], W, H)).toBeNull();
  });

  it('越界坐标先夹到画布内，宽高不超过 1', () => {
    const box = boxFromCoor([[-200, -100], [W + 300, H + 200]], W, H);
    expect(box).not.toBeNull();
    expect(box![0]).toBeCloseTo(0.5, 5);
    expect(box![1]).toBeCloseTo(0.5, 5);
    expect(box![2]).toBeLessThanOrEqual(1);
    expect(box![3]).toBeLessThanOrEqual(1);
    expect(box![2]).toBeCloseTo(1, 5);
    expect(box![3]).toBeCloseTo(1, 5);
  });
});

describe('polygon 换算', () => {
  it('顶点往返一致', () => {
    const polygon: Array<[number, number]> = [
      [0.1, 0.5],
      [0.3, 0.4],
      [0.4, 0.8],
    ];
    const coor = coorFromPolygon(polygon, W, H);
    expect(coor).toEqual([
      [128, 400],
      [384, 320],
      [512, 640],
    ]);
    expect(polygonFromCoor(coor, W, H)).toEqual(polygon.map(([x, y]) => [
      Number(x.toFixed(6)),
      Number(y.toFixed(6)),
    ]));
  });

  it('少于 3 点返回 null', () => {
    expect(polygonFromCoor([[0, 0], [10, 10]], W, H)).toBeNull();
  });
});

describe('置信度线型（设计铁律）', () => {
  const color = '#FF9147';

  it('≥0.7 实线（无 lineDash、无 hatch）', () => {
    expect(confidenceStyle(0.7, color)).toEqual({});
    expect(confidenceStyle(0.95, color)).toEqual({});
  });

  it('0.4–0.7 虚线（无 hatch）', () => {
    const style = confidenceStyle(0.55, color);
    expect(style.lineDash).toEqual([6, 4]);
    expect(style.hatch).toBeUndefined();
  });

  it('<0.4 虚线 + 45° 斜纹', () => {
    const style = confidenceStyle(0.31, color);
    expect(style.lineDash).toEqual([4, 3]);
    expect(style.hatch?.gap).toBe(7);
    expect(style.hatch?.color).toMatch(/^rgba\(255, 145, 71, 0\.55\)$/);
  });

  it('无置信度（人工）用实线', () => {
    expect(confidenceStyle(null, color)).toEqual({});
    expect(confidenceStyle(undefined, color)).toEqual({});
  });
});

describe('工具函数', () => {
  it('clamp01 截断并保留 6 位', () => {
    expect(clamp01(-1)).toBe(0);
    expect(clamp01(2)).toBe(1);
    expect(clamp01(0.1234567)).toBe(0.123457);
    expect(clamp01(Number.NaN)).toBe(0);
  });

  it('hexToRgba 支持 3 位与 6 位', () => {
    expect(hexToRgba('#f00', 0.5)).toBe('rgba(255, 0, 0, 0.5)');
    expect(hexToRgba('#FF9147', 0.12)).toBe('rgba(255, 145, 71, 0.12)');
  });

  it('hexToRgba 对 rgb() 输入保留原色', () => {
    expect(hexToRgba('rgb(10, 20, 30)', 0.4)).toBe('rgba(10, 20, 30, 0.4)');
  });
});
