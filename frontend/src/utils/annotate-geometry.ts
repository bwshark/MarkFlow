/**
 * 标注几何换算与置信度视觉映射（画布工作台共用，纯函数、无 DOM 依赖）。
 *
 * 两套坐标：
 *  - 后端：归一化。box = `[xc, yc, w, h]`，polygon = `[[x, y], ...]`，均在 [0,1]。
 *  - 画布（sciherd-image-tag）：原图像素。box = `[[x0,y0],[x1,y1]]`，polygon = `[[x,y], ...]`。
 *
 * 设计铁律：置信度用线型表达，不与来源色相抢占同一编码维度。
 *  ≥0.7 实线；0.4–0.7 虚线；<0.4 虚线 + 45° 斜纹（hatch）。
 */

export type NormalizedBox = [number, number, number, number];
export type NormalizedPolygon = Array<[number, number]>;
export type PixelPoint = [number, number];

export interface ConfidenceStyle {
  lineDash?: number[];
  hatch?: { gap: number; color: string };
}

export function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, Number(value.toFixed(6))));
}

/** #RGB / #RRGGBB / rgb(a) → rgba(r, g, b, alpha)。 */
export function hexToRgba(color: string, alpha: number): string {
  const raw = color.trim();
  if (raw.startsWith('rgb')) {
    return raw.replace(/rgba?\(([^)]+)\)/, (_match, body: string) => {
      const parts = body.split(',').map((item) => item.trim());
      return `rgba(${parts[0]}, ${parts[1]}, ${parts[2]}, ${alpha})`;
    });
  }
  let hex = raw.replace('#', '');
  if (hex.length === 3) {
    hex = hex
      .split('')
      .map((ch) => ch + ch)
      .join('');
  }
  const r = Number.parseInt(hex.slice(0, 2), 16) || 0;
  const g = Number.parseInt(hex.slice(2, 4), 16) || 0;
  const b = Number.parseInt(hex.slice(4, 6), 16) || 0;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/** 置信度 → 线型（无置信度视为人工标注，用实线）。 */
export function confidenceStyle(
  confidence: number | null | undefined,
  color: string,
): ConfidenceStyle {
  if (confidence == null) return {};
  if (confidence >= 0.7) return {};
  if (confidence >= 0.4) return { lineDash: [6, 4] };
  return { lineDash: [4, 3], hatch: { gap: 7, color: hexToRgba(color, 0.55) } };
}

/** 归一化框 → 画布像素两点（左上 / 右下）。 */
export function coorFromBox(box: NormalizedBox, width: number, height: number): [PixelPoint, PixelPoint] {
  const [xc, yc, w, h] = box;
  return [
    [(xc - w / 2) * width, (yc - h / 2) * height],
    [(xc + w / 2) * width, (yc + h / 2) * height],
  ];
}

/** 画布像素两点 → 归一化框（容忍反向拖拽与越界；退化框返回 null）。 */
export function boxFromCoor(
  coor: PixelPoint[],
  width: number,
  height: number,
): NormalizedBox | null {
  if (coor.length < 2) return null;
  const [[ax, ay], [bx, by]] = coor;
  // 先夹到画布内，再算中心/宽高，保证宽高不超过 1（后端要求四元组均在 [0,1]）
  const x0 = Math.max(0, Math.min(ax, bx));
  const x1 = Math.min(width, Math.max(ax, bx));
  const y0 = Math.max(0, Math.min(ay, by));
  const y1 = Math.min(height, Math.max(ay, by));
  const w = (x1 - x0) / (width || 1);
  const h = (y1 - y0) / (height || 1);
  if (w <= 0.001 || h <= 0.001) return null;
  return [
    clamp01((x0 + x1) / 2 / (width || 1)),
    clamp01((y0 + y1) / 2 / (height || 1)),
    clamp01(w),
    clamp01(h),
  ];
}

/** 归一化多边形 → 画布像素点集。 */
export function coorFromPolygon(
  polygon: NormalizedPolygon,
  width: number,
  height: number,
): PixelPoint[] {
  return polygon.map(([x, y]) => [x * width, y * height]);
}

/** 画布像素点集 → 归一化多边形（少于 3 点返回 null）。 */
export function polygonFromCoor(
  coor: PixelPoint[],
  width: number,
  height: number,
): NormalizedPolygon | null {
  const points = coor
    .map(([x, y]) => [clamp01(x / (width || 1)), clamp01(y / (height || 1))] as [number, number])
    .filter((point) => Number.isFinite(point[0]) && Number.isFinite(point[1]));
  if (points.length < 3) return null;
  return points;
}
