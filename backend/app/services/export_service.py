"""多格式导出与数据集划分（规格 F-P0-07 / §6.2 / §11.3）。

- **导出**：YOLO / YOLO-Seg / COCO / VOC / CreateML，ZIP 打包（全量或选中），
  默认排除金标准样本（§5.4），并触发数据集快照指纹、ZIP 内附 ``snapshot_manifest.json``；
- **降级**：segmentation → detection 时多边形按外接矩形降级，并写入 ``export_report.json``
  告警明细（不静默转换，F-P0-01）；
- **划分**：``image.split`` 落库；未划分样本按比例确定性分配（seed 派生自 dataset.id），
  保证同数据集多次导出/划分结果一致（可复现）。
"""

from __future__ import annotations

import json
import os
import random
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.storage import export_tmp_dir
from app.models.annotation import Annotation
from app.models.dataset import Category, Dataset, Image
from app.schemas.snapshot import SnapshotDetailOut
from app.schemas.transfer import ExportIn, SplitOut
from app.services.snapshot_service import SnapshotService

_SPLITS = ("train", "val", "test")


def parse_ratio(ratio: str) -> tuple[float, float, float]:
    """解析 ``train:val:test`` 比例字符串。"""
    try:
        parts = [float(p) for p in ratio.split(":")]
    except ValueError as exc:  # pragma: no cover - 由 DTO 正则兜底
        raise AppError(ErrorCode.VALIDATION_ERROR, f"非法划分比例：{ratio}") from exc
    if len(parts) != 3 or sum(parts) <= 0:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"非法划分比例：{ratio}")
    return parts[0], parts[1], parts[2]


def allocate_counts(total: int, ratio: str) -> dict[str, int]:
    """按比例分配样本数（非零份额至少 1 张，余数归 train）。"""
    weights = parse_ratio(ratio)
    weights_sum = sum(weights)
    nonzero = [name for name, weight in zip(_SPLITS, weights, strict=True) if weight > 0]
    if total <= 0 or not nonzero:
        return {name: 0 for name in _SPLITS}

    counts = {name: int(total * weight / weights_sum) for name, weight in zip(_SPLITS, weights, strict=True)}
    if total >= len(nonzero):
        for name in nonzero:
            if counts[name] == 0:
                counts[name] = 1

    diff = total - sum(counts.values())
    if diff > 0:
        primary = "train" if weights[0] > 0 else nonzero[0]
        counts[primary] += diff
    elif diff < 0:
        for _ in range(-diff):
            donor = max(nonzero, key=lambda name: counts[name])
            if counts[donor] <= 1:
                break
            counts[donor] -= 1
    return counts


def assign_splits(image_ids: list[int], ratio: str, seed: int) -> dict[int, str]:
    """确定性划分：按 seed 洗牌后按比例切片。"""
    ordered = sorted(image_ids)
    random.Random(seed).shuffle(ordered)
    counts = allocate_counts(len(ordered), ratio)
    result: dict[int, str] = {}
    cursor = 0
    for name in _SPLITS:
        for image_id in ordered[cursor : cursor + counts[name]]:
            result[image_id] = name
        cursor += counts[name]
    # 极端比例下可能有残留（如权重全在 train 时的舍入），统一归 train
    for image_id in ordered[cursor:]:
        result[image_id] = "train"
    return result


class ExportService:
    """导出与划分领域服务。"""

    @staticmethod
    def split(dataset: Dataset, ratio: str, seed: int | None, db: Session) -> SplitOut:
        """设置划分比例并落库到 ``image.split``。"""
        images = (
            db.execute(
                select(Image)
                .where(Image.dataset_id == dataset.id, Image.deleted_at.is_(None))
                .order_by(Image.id)
            )
            .scalars()
            .all()
        )
        effective_seed = seed if seed is not None else dataset.id
        mapping = assign_splits([image.id for image in images], ratio, effective_seed)
        for image in images:
            image.split = mapping[image.id]
        dataset.split_ratio = ratio
        db.commit()

        counts = {name: sum(1 for value in mapping.values() if value == name) for name in _SPLITS}
        return SplitOut(
            dataset_id=dataset.id,
            ratio=ratio,
            seed=effective_seed,
            total=len(images),
            counts=counts,
        )

    @staticmethod
    def export(
        dataset: Dataset,
        dto: ExportIn,
        user_id: int,
        db: Session,
    ) -> tuple[Path, str, SnapshotDetailOut | None, list[str]]:
        """生成导出 ZIP，返回（文件路径, 下载名, 快照, 告警）。"""
        images = ExportService._select_images(dataset, dto, db)
        if not images:
            raise AppError(ErrorCode.EXPORT_EMPTY)

        image_ids = [image.id for image in images]
        categories = (
            db.execute(
                select(Category)
                .where(Category.project_id == dataset.project_id, Category.deleted_at.is_(None))
                .order_by(Category.id)
            )
            .scalars()
            .all()
        )
        if not categories:
            raise AppError(ErrorCode.EXPORT_EMPTY, "项目未定义类别字典，无法导出")

        annotations = (
            db.execute(
                select(Annotation)
                .where(Annotation.image_id.in_(image_ids))
                .order_by(Annotation.id)
            )
            .scalars()
            .all()
        )
        anns_by_image: dict[int, list[Annotation]] = {}
        for ann in annotations:
            anns_by_image.setdefault(ann.image_id, []).append(ann)

        split_of = ExportService._resolve_splits(dataset, images, dto)

        snapshot: SnapshotDetailOut | None = None
        if dto.create_snapshot:
            snapshot = SnapshotService.create(
                dataset,
                user_id,
                db,
                note=f"export:{dto.format}",
            )

        warnings: list[str] = []
        zip_path = export_tmp_dir() / f"ds{dataset.id}_{uuid.uuid4().hex[:12]}.zip"
        cat_index = {category.id: index for index, category in enumerate(categories)}
        cat_by_id = {category.id: category for category in categories}

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            if dto.format in ("yolo", "yolo-seg"):
                ExportService._write_yolo(zf, images, anns_by_image, cat_index, cat_by_id, split_of, dto, warnings)
            elif dto.format == "coco":
                ExportService._write_coco(zf, images, anns_by_image, categories, split_of, dto, warnings)
            elif dto.format == "voc":
                ExportService._write_voc(zf, images, anns_by_image, cat_by_id, split_of, dto, warnings)
            else:
                ExportService._write_createml(zf, images, anns_by_image, cat_by_id, split_of, dto, warnings)

            report = {
                "format": dto.format,
                "dataset_id": dataset.id,
                "generated_at": datetime.now(UTC).isoformat(),
                "images": len(images),
                "annotations": len(annotations),
                "include_images": dto.include_images,
                "include_golden": dto.include_golden,
                "splits": {
                    name: sum(1 for value in split_of.values() if value == name)
                    for name in set(split_of.values())
                },
                "warnings": warnings,
            }
            zf.writestr("export_report.json", json.dumps(report, ensure_ascii=False, indent=2))
            if snapshot is not None:
                zf.writestr(
                    "snapshot_manifest.json",
                    json.dumps(snapshot.manifest, ensure_ascii=False, indent=2),
                )

        safe_name = "".join(ch for ch in dataset.name if ch not in '\\/:*?"<>|').strip() or f"dataset-{dataset.id}"
        stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        download_name = f"{safe_name}_{dto.format}_{stamp}.zip"
        return zip_path, download_name, snapshot, warnings

    # ------------------------------------------------------------
    # 选择与划分
    # ------------------------------------------------------------

    @staticmethod
    def _select_images(dataset: Dataset, dto: ExportIn, db: Session) -> list[Image]:
        stmt = select(Image).where(Image.dataset_id == dataset.id, Image.deleted_at.is_(None))
        if not dto.include_golden:
            stmt = stmt.where(Image.is_golden.is_(False))
        if dto.image_ids:
            stmt = stmt.where(Image.id.in_(dto.image_ids))
        return list(db.execute(stmt.order_by(Image.id)).scalars().all())

    @staticmethod
    def _resolve_splits(dataset: Dataset, images: list[Image], dto: ExportIn) -> dict[int, str]:
        """确定每张图的输出子集：显式划分优先，'none' 按比例确定性补齐。"""
        if not dto.use_split:
            return {image.id: "all" for image in images}
        if dto.ratio:
            return assign_splits([image.id for image in images], dto.ratio, dataset.id)

        ratio = dataset.split_ratio or "8:1:1"
        resolved = {
            image.id: image.split
            for image in images
            if image.split in _SPLITS
        }
        pending = [image.id for image in images if image.id not in resolved]
        if pending:
            resolved.update(assign_splits(pending, ratio, dataset.id))
        return resolved

    # ------------------------------------------------------------
    # 格式写入
    # ------------------------------------------------------------

    @staticmethod
    def _unique_name(image: Image, used: set[str]) -> str:
        """同名素材去重（保持原始文件名优先）。"""
        name = os.path.basename(image.filename or f"image_{image.id}.jpg")
        if name not in used:
            used.add(name)
            return name
        stem, ext = os.path.splitext(name)
        alt = f"{stem}_{image.id}{ext}"
        used.add(alt)
        return alt

    @staticmethod
    def _put_image(zf: zipfile.ZipFile, image: Image, arcname: str) -> bool:
        """把素材文件写入 ZIP；文件缺失返回 False。"""
        if not image.file_path or not Path(image.file_path).exists():
            return False
        zf.write(image.file_path, arcname)
        return True

    @staticmethod
    def _write_yolo(
        zf: zipfile.ZipFile,
        images: list[Image],
        anns_by_image: dict[int, list[Annotation]],
        cat_index: dict[int, int],
        cat_by_id: dict[int, Category],
        split_of: dict[int, str],
        dto: ExportIn,
        warnings: list[str],
    ) -> None:
        """YOLO 检测 / 分割格式：images/{split} + labels/{split} + data.yaml。"""
        seg = dto.format == "yolo-seg"
        used: set[str] = set()
        present_splits: set[str] = set()

        for image in images:
            split = split_of.get(image.id, "all")
            name = ExportService._unique_name(image, used)
            stem = os.path.splitext(name)[0]
            label_lines: list[str] = []

            for ann in anns_by_image.get(image.id, []):
                index = cat_index.get(ann.category_id)
                if index is None:
                    warnings.append(f"类别缺失，已跳过：image={image.id} category={ann.category_id}")
                    continue
                if seg:
                    points = ExportService._polygon_of(ann.geometry_json, image)
                    if points is None:
                        points = ExportService._rect_points(ann.geometry_json, image)
                    if not points:
                        warnings.append(f"无法解析几何，已跳过：annotation={ann.id}")
                        continue
                    coords = " ".join(f"{x:.6f} {y:.6f}" for x, y in points)
                    label_lines.append(f"{index} {coords}")
                else:
                    box = ExportService._box_of(ann.geometry_json, image)
                    if box is None:
                        warnings.append(f"无法解析几何，已跳过：annotation={ann.id}")
                        continue
                    xc, yc, w, h = box
                    label_lines.append(f"{index} {xc:.6f} {yc:.6f} {w:.6f} {h:.6f}")
                    if ann.shape_type in ("polygon", "mask"):
                        warnings.append(
                            f"多边形按外接矩形降级为检测框：annotation={ann.id}（segmentation→detection）"
                        )

            if dto.include_images and not ExportService._put_image(zf, image, f"images/{split}/{name}"):
                warnings.append(f"素材文件缺失，已跳过：{image.filename}")
                continue
            present_splits.add(split)
            zf.writestr(f"labels/{split}/{stem}.txt", "\n".join(label_lines))

        lines = ["# MarkFlow YOLO 导出", "path: ."]
        for split in _SPLITS + ("all",):
            if split in present_splits:
                lines.append(f"{split}: images/{split}")
        lines.append(f"nc: {len(cat_index)}")
        lines.append("names:")
        for category in cat_by_id.values():
            lines.append(f"  - {category.name}")
        zf.writestr("data.yaml", "\n".join(lines) + "\n")

    @staticmethod
    def _write_coco(
        zf: zipfile.ZipFile,
        images: list[Image],
        anns_by_image: dict[int, list[Annotation]],
        categories: list[Category],
        split_of: dict[int, str],
        dto: ExportIn,
        warnings: list[str],
    ) -> None:
        """COCO JSON：annotations.json + images/{split}。"""
        cat_id_index = {category.id: index + 1 for index, category in enumerate(categories)}
        used: set[str] = set()
        coco_images: list[dict[str, Any]] = []
        coco_anns: list[dict[str, Any]] = []
        sets: dict[str, list[str]] = {}
        ann_seq = 1

        for image in images:
            split = split_of.get(image.id, "all")
            name = ExportService._unique_name(image, used)
            if dto.include_images and not ExportService._put_image(zf, image, f"images/{split}/{name}"):
                warnings.append(f"素材文件缺失，已跳过：{image.filename}")
                continue
            coco_images.append(
                {
                    "id": image.id,
                    "file_name": f"images/{split}/{name}",
                    "width": image.width,
                    "height": image.height,
                }
            )
            sets.setdefault(split, []).append(name)

            for ann in anns_by_image.get(image.id, []):
                category_id = cat_id_index.get(ann.category_id)
                if category_id is None:
                    warnings.append(f"类别缺失，已跳过：annotation={ann.id}")
                    continue
                box = ExportService._box_abs(ann.geometry_json, image)
                if box is None:
                    warnings.append(f"无法解析几何，已跳过：annotation={ann.id}")
                    continue
                x, y, w, h = box
                item: dict[str, Any] = {
                    "id": ann_seq,
                    "image_id": image.id,
                    "category_id": category_id,
                    "bbox": [round(x, 3), round(y, 3), round(w, 3), round(h, 3)],
                    "area": round(w * h, 3),
                    "iscrowd": 0,
                }
                polygon = ExportService._polygon_abs(ann.geometry_json, image)
                if polygon:
                    item["segmentation"] = [polygon]
                coco_anns.append(item)
                ann_seq += 1

        payload = {
            "info": {
                "description": "MarkFlow COCO 导出",
                "version": "1.0",
                "date_created": datetime.now(UTC).isoformat(),
            },
            "licenses": [],
            "images": coco_images,
            "annotations": coco_anns,
            "categories": [
                {
                    "id": index + 1,
                    "name": category.name,
                    "supercategory": category.supercategory or "markflow",
                }
                for index, category in enumerate(categories)
            ],
        }
        zf.writestr("annotations.json", json.dumps(payload, ensure_ascii=False, indent=2))
        for split, names in sets.items():
            zf.writestr(f"image_sets/{split}.txt", "\n".join(names) + "\n")

    @staticmethod
    def _write_voc(
        zf: zipfile.ZipFile,
        images: list[Image],
        anns_by_image: dict[int, list[Annotation]],
        cat_by_id: dict[int, Category],
        split_of: dict[int, str],
        dto: ExportIn,
        warnings: list[str],
    ) -> None:
        """Pascal VOC：Annotations/*.xml + JPEGImages/ + ImageSets/Main/{split}.txt。"""
        used: set[str] = set()
        sets: dict[str, list[str]] = {}

        for image in images:
            split = split_of.get(image.id, "all")
            name = ExportService._unique_name(image, used)
            stem = os.path.splitext(name)[0]
            if dto.include_images and not ExportService._put_image(zf, image, f"JPEGImages/{name}"):
                warnings.append(f"素材文件缺失，已跳过：{image.filename}")
                continue
            sets.setdefault(split, []).append(stem)

            objects: list[str] = []
            for ann in anns_by_image.get(image.id, []):
                category = cat_by_id.get(ann.category_id)
                if category is None:
                    warnings.append(f"类别缺失，已跳过：annotation={ann.id}")
                    continue
                box = ExportService._box_abs(ann.geometry_json, image)
                if box is None:
                    warnings.append(f"无法解析几何，已跳过：annotation={ann.id}")
                    continue
                x, y, w, h = box
                objects.append(
                    "  <object>\n"
                    f"    <name>{escape(category.name)}</name>\n"
                    "    <pose>Unspecified</pose>\n"
                    "    <truncated>0</truncated>\n"
                    "    <difficult>0</difficult>\n"
                    "    <bndbox>\n"
                    f"      <xmin>{int(round(x))}</xmin>\n"
                    f"      <ymin>{int(round(y))}</ymin>\n"
                    f"      <xmax>{int(round(x + w))}</xmax>\n"
                    f"      <ymax>{int(round(y + h))}</ymax>\n"
                    "    </bndbox>\n"
                    "  </object>\n"
                )

            xml = (
                "<annotation>\n"
                f"  <folder>{split}</folder>\n"
                f"  <filename>{escape(name)}</filename>\n"
                "  <source><database>MarkFlow</database></source>\n"
                "  <size>\n"
                f"    <width>{image.width}</width>\n"
                f"    <height>{image.height}</height>\n"
                "    <depth>3</depth>\n"
                "  </size>\n"
                "  <segmented>0</segmented>\n"
                f"{''.join(objects)}"
                "</annotation>\n"
            )
            zf.writestr(f"Annotations/{stem}.xml", xml)

        for split, stems in sets.items():
            zf.writestr(f"ImageSets/Main/{split}.txt", "\n".join(stems) + "\n")

    @staticmethod
    def _write_createml(
        zf: zipfile.ZipFile,
        images: list[Image],
        anns_by_image: dict[int, list[Annotation]],
        cat_by_id: dict[int, Category],
        split_of: dict[int, str],
        dto: ExportIn,
        warnings: list[str],
    ) -> None:
        """CreateML 目标检测 JSON：annotations.json + images/{split}。"""
        used: set[str] = set()
        payload: list[dict[str, Any]] = []

        for image in images:
            split = split_of.get(image.id, "all")
            name = ExportService._unique_name(image, used)
            if dto.include_images and not ExportService._put_image(zf, image, f"images/{split}/{name}"):
                warnings.append(f"素材文件缺失，已跳过：{image.filename}")
                continue
            items: list[dict[str, Any]] = []
            for ann in anns_by_image.get(image.id, []):
                category = cat_by_id.get(ann.category_id)
                if category is None:
                    warnings.append(f"类别缺失，已跳过：annotation={ann.id}")
                    continue
                box = ExportService._box_abs(ann.geometry_json, image)
                if box is None:
                    warnings.append(f"无法解析几何，已跳过：annotation={ann.id}")
                    continue
                x, y, w, h = box
                items.append(
                    {
                        "label": category.name,
                        "coordinates": {
                            "x": round(x + w / 2, 3),
                            "y": round(y + h / 2, 3),
                            "width": round(w, 3),
                            "height": round(h, 3),
                        },
                    }
                )
            payload.append({"image": f"images/{split}/{name}", "annotations": items})

        zf.writestr("annotations.json", json.dumps(payload, ensure_ascii=False, indent=2))

    # ------------------------------------------------------------
    # 几何解析（归一化 → 归一化 / 绝对像素）
    # ------------------------------------------------------------

    @staticmethod
    def _box_norm(geometry: Any) -> tuple[float, float, float, float] | None:
        """解析归一化 ``[xc, yc, w, h]``（支持裸数组与 ``{"box": ...}``）。"""
        raw = geometry
        if isinstance(geometry, dict):
            for key in ("box", "bbox", "rect"):
                if key in geometry:
                    raw = geometry[key]
                    break
            else:
                polygon = geometry.get("points") or geometry.get("polygon")
                return ExportService._polygon_box(polygon) if polygon else None
        if isinstance(raw, list | tuple) and len(raw) == 4 and all(
            isinstance(value, int | float) for value in raw
        ):
            xc, yc, w, h = (float(value) for value in raw)
            if w <= 0 or h <= 0:
                return None
            return xc, yc, w, h
        return ExportService._polygon_box(ExportService._polygon_raw(raw))

    @staticmethod
    def _polygon_raw(geometry: Any) -> list[Any] | None:
        """取出多边形顶点数组。"""
        if isinstance(geometry, dict):
            geometry = geometry.get("points") or geometry.get("polygon")
        if isinstance(geometry, list) and geometry and all(
            isinstance(point, list | tuple) and len(point) >= 2 for point in geometry
        ):
            return geometry
        return None

    @staticmethod
    def _polygon_box(points: list[Any] | None) -> tuple[float, float, float, float] | None:
        """多边形 → 归一化中心框。"""
        if not points:
            return None
        xs = [float(point[0]) for point in points]
        ys = [float(point[1]) for point in points]
        x_min, x_max = max(0.0, min(xs)), min(1.0, max(xs))
        y_min, y_max = max(0.0, min(ys)), min(1.0, max(ys))
        width, height = x_max - x_min, y_max - y_min
        if width <= 0 or height <= 0:
            return None
        return (x_min + x_max) / 2, (y_min + y_max) / 2, width, height

    @staticmethod
    def _box_of(geometry: Any, _image: Image) -> tuple[float, float, float, float] | None:
        """归一化中心框（YOLO 输出）。"""
        return ExportService._box_norm(geometry)

    @staticmethod
    def _box_abs(geometry: Any, image: Image) -> tuple[float, float, float, float] | None:
        """归一化中心框 → 绝对像素 ``[x, y, w, h]``（COCO/VOC/CreateML 输出）。"""
        box = ExportService._box_norm(geometry)
        if box is None or image.width <= 0 or image.height <= 0:
            return None
        xc, yc, w, h = box
        abs_w = max(1.0, min(w * image.width, float(image.width)))
        abs_h = max(1.0, min(h * image.height, float(image.height)))
        x = min(max(0.0, (xc * image.width) - abs_w / 2), image.width - abs_w)
        y = min(max(0.0, (yc * image.height) - abs_h / 2), image.height - abs_h)
        return x, y, abs_w, abs_h

    @staticmethod
    def _polygon_of(geometry: Any, image: Image) -> list[tuple[float, float]] | None:
        """归一化多边形（YOLO-Seg 输出）。"""
        raw = ExportService._polygon_raw(geometry)
        if not raw:
            return None
        return [(max(0.0, min(1.0, float(p[0]))), max(0.0, min(1.0, float(p[1])))) for p in raw]

    @staticmethod
    def _rect_points(geometry: Any, image: Image) -> list[tuple[float, float]] | None:
        """框 → 四角多边形（YOLO-Seg 对检测框的显式降级）。"""
        box = ExportService._box_norm(geometry)
        if box is None:
            return None
        xc, yc, w, h = box
        x1, y1 = max(0.0, xc - w / 2), max(0.0, yc - h / 2)
        x2, y2 = min(1.0, xc + w / 2), min(1.0, yc + h / 2)
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]

    @staticmethod
    def _polygon_abs(geometry: Any, image: Image) -> list[float] | None:
        """归一化多边形 → COCO 扁平绝对坐标数组。"""
        raw = ExportService._polygon_raw(geometry)
        if not raw or image.width <= 0 or image.height <= 0:
            return None
        flat: list[float] = []
        for point in raw:
            flat.extend(
                [
                    round(max(0.0, min(1.0, float(point[0]))) * image.width, 3),
                    round(max(0.0, min(1.0, float(point[1]))) * image.height, 3),
                ]
            )
        return flat
