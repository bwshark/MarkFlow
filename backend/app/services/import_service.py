"""多格式标注导入（规格 F-P0-06 / §6.1 / §11.3）。

支持 ZIP 包内的 YOLO（检测/分割）、COCO JSON、Pascal VOC XML、LabelMe JSON：
- 素材：可选随包导入图片（已存在同名的直接复用，不重复落盘）；
- 类别：按名称匹配项目类别字典，可自动创建缺失类别，也可用 ``class_mapping`` 显式映射；
- 血缘：写入 ``source='import'`` 与 ``provenance_json``（原始路径 / 格式 / 批次 / schema 版本），
  满足"导入数据自动登记 provenance"（规格 §6.1）。
"""

from __future__ import annotations

import io
import json
import shutil
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.storage import dataset_dir, image_exts, import_batch_dir, safe_filename
from app.models.annotation import Annotation
from app.models.dataset import Category, Dataset, Image
from app.schemas.transfer import ImportOut
from app.utils.hashing import file_md5

# 类别调色板（与设计系统 Provenance 无关，仅用于新类别默认色）
_PALETTE = ("#f97316", "#22d3ee", "#a3e635", "#f472b6", "#94a3b8", "#2dd4bf", "#facc15", "#c084fc")

# 标签 schema 版本（与快照一致）
_IMPORT_SCHEMA_VERSION = 1


@dataclass
class RawLabel:
    """解析后的中间标签：几何已归一化。"""

    stem: str
    category: str
    shape_type: str
    geometry: list[Any]
    origin: str


@dataclass
class ParseResult:
    """单个格式的解析结果。"""

    labels: list[RawLabel] = field(default_factory=list)
    dims: dict[str, tuple[int, int]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class ImportService:
    """导入领域服务。"""

    @staticmethod
    def import_annotations(
        dataset: Dataset,
        *,
        filename: str,
        data: bytes,
        fmt: str,
        import_images: bool,
        class_mapping: dict[str, str] | None,
        create_missing: bool,
        user_id: int,
        db: Session,
    ) -> ImportOut:
        """解包 ZIP → 导入素材 → 解析标签 → 写入标注（带 provenance）。"""
        if fmt not in ("yolo", "yolo-seg", "coco", "voc", "labelme"):
            raise AppError(ErrorCode.IMPORT_FORMAT_UNSUPPORTED, f"不支持的导入格式：{fmt}")
        if not filename.lower().endswith(".zip"):
            raise AppError(ErrorCode.IMPORT_ARCHIVE_INVALID, "导入包需为 .zip")

        batch_id = uuid.uuid4().hex[:16]
        root = import_batch_dir(batch_id)
        try:
            ImportService._extract_zip(data, root)
            warnings: list[str] = []

            existing = ImportService._dataset_images(dataset.id, db)
            created_images = 0
            imported_by_stem: dict[str, Image] = {}
            if import_images:
                created_images, imported_by_stem = ImportService._import_images(
                    dataset, root, existing, batch_id, user_id, db, warnings
                )
            image_by_stem = ImportService._index_by_stem(ImportService._dataset_images(dataset.id, db))
            # 包内素材可能因同名重命名（cow.png -> cow_1.png），按原始 stem 覆盖匹配
            image_by_stem.update(imported_by_stem)

            parsed = ImportService._parse(fmt, root)
            warnings.extend(parsed.warnings)

            mapping = {key.strip().lower(): value.strip() for key, value in (class_mapping or {}).items()}
            category_by_name = {
                category.name.strip().lower(): category
                for category in ImportService._project_categories(dataset.project_id, db)
            }
            created_categories = 0
            annotation_count = 0
            skipped = 0
            touched: set[int] = set()

            for label in parsed.labels:
                image = image_by_stem.get(label.stem.lower())
                if image is None:
                    skipped += 1
                    warnings.append(f"未匹配到图片，已跳过：{label.stem}（{label.origin}）")
                    continue

                target_name = mapping.get(label.category.strip().lower(), label.category.strip())
                category = category_by_name.get(target_name.lower())
                if category is None:
                    if not create_missing:
                        skipped += 1
                        warnings.append(f"类别不存在且未开启自动创建，已跳过：{target_name}")
                        continue
                    category = Category(
                        project_id=dataset.project_id,
                        name=target_name,
                        color=_PALETTE[created_categories % len(_PALETTE)],
                    )
                    db.add(category)
                    db.flush()
                    category_by_name[target_name.lower()] = category
                    created_categories += 1

                dims = ImportService._dims_of(image, parsed.dims.get(label.stem))
                geometry = ImportService._normalize_geometry(label, image, dims, warnings)
                if geometry is None:
                    skipped += 1
                    continue

                db.add(
                    Annotation(
                        image_id=image.id,
                        category_id=category.id,
                        shape_type=label.shape_type,
                        geometry_json=geometry,
                        confidence=None,
                        source="import",
                        provenance_json={
                            "source": "import",
                            "format": fmt,
                            "original_path": label.origin,
                            "import_batch": batch_id,
                            "schema_version": _IMPORT_SCHEMA_VERSION,
                            "original_category": label.category,
                        },
                        creator_id=user_id,
                    )
                )
                annotation_count += 1
                touched.add(image.id)

            for image_id in touched:
                image = db.get(Image, image_id)
                if image is not None:
                    image.annotation_status = "approved"
                    image.annotation_version = (image.annotation_version or 0) + 1

            if created_images:
                dataset.file_count = (dataset.file_count or 0) + created_images
                if dataset.status == 1:
                    dataset.status = 2
            dataset.annotation_count = int(
                db.scalar(
                    select(func.count(Annotation.id))
                    .join(Image, Image.id == Annotation.image_id)
                    .where(Image.dataset_id == dataset.id)
                )
                or 0
            )
            db.commit()

            return ImportOut(
                format=fmt,
                batch_id=batch_id,
                created_images=created_images,
                existing_images=len(image_by_stem),
                created_categories=created_categories,
                annotations=annotation_count,
                skipped=skipped,
                warnings=warnings[:200],
            )
        finally:
            shutil.rmtree(root, ignore_errors=True)

    # ------------------------------------------------------------
    # 素材
    # ------------------------------------------------------------

    @staticmethod
    def _extract_zip(data: bytes, target: Path) -> None:
        """安全解压：拒绝绝对路径与路径穿越。"""
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                base = target.resolve()
                for member in archive.infolist():
                    if member.is_dir():
                        continue
                    name = member.filename.replace("\\", "/")
                    destination = (base / name).resolve()
                    if base not in destination.parents and destination != base:
                        raise AppError(ErrorCode.PATH_TRAVERSAL_BLOCKED)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as source, destination.open("wb") as output:
                        shutil.copyfileobj(source, output)
        except zipfile.BadZipFile as exc:
            raise AppError(ErrorCode.IMPORT_ARCHIVE_INVALID) from exc

    @staticmethod
    def _dataset_images(dataset_id: int, db: Session) -> list[Image]:
        return list(
            db.execute(
                select(Image)
                .where(Image.dataset_id == dataset_id, Image.deleted_at.is_(None))
                .order_by(Image.id)
            )
            .scalars()
            .all()
        )

    @staticmethod
    def _project_categories(project_id: int, db: Session) -> list[Category]:
        return list(
            db.execute(
                select(Category)
                .where(Category.project_id == project_id, Category.deleted_at.is_(None))
                .order_by(Category.id)
            )
            .scalars()
            .all()
        )

    @staticmethod
    def _index_by_stem(images: list[Image]) -> dict[str, Image]:
        return {Path(image.filename).stem.lower(): image for image in images}

    @staticmethod
    def _import_images(
        dataset: Dataset,
        root: Path,
        existing: list[Image],
        batch_id: str,
        user_id: int,
        db: Session,
        warnings: list[str],
    ) -> tuple[int, dict[str, Image]]:
        """把包内图片落到数据集目录（同名已存在则复用，不覆盖）。

        Returns:
            (新建图片数, {原始文件名 stem: Image})；后者保证标签按包内原始名匹配，
            不受落盘重命名影响。
        """
        names = {image.filename for image in existing}
        target_dir = dataset_dir(dataset.project_id, dataset.id)
        exts = image_exts()
        created = 0
        imported: dict[str, Image] = {}

        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in exts:
                continue
            relative = path.relative_to(root).as_posix()
            name = safe_filename(path.name)
            origin_stem = Path(name).stem.lower()
            if name in names:
                matched = next((item for item in existing if item.filename == name), None)
                if matched is not None:
                    imported.setdefault(origin_stem, matched)
                continue

            candidate = target_dir / name
            index = 1
            while candidate.exists() or name in names:
                candidate = target_dir / f"{Path(name).stem}_{index}{Path(name).suffix}"
                index += 1
            shutil.copy2(path, candidate)

            width, height = 0, 0
            try:
                from PIL import Image as PILImage

                with PILImage.open(candidate) as handle:
                    width, height = handle.size
            except Exception:  # noqa: BLE001 - 解码失败不阻断导入
                warnings.append(f"图片解码失败，尺寸记为 0：{name}")

            image = Image(
                dataset_id=dataset.id,
                filename=candidate.name,
                file_path=str(candidate),
                width=width,
                height=height,
                file_size=candidate.stat().st_size,
                md5=file_md5(candidate),
                split="none",
                provenance_json={
                    "source": "import",
                    "original_path": relative,
                    "import_batch": batch_id,
                    "schema_version": _IMPORT_SCHEMA_VERSION,
                    "operator_id": user_id,
                },
            )
            db.add(image)
            names.add(candidate.name)
            imported[origin_stem] = image
            created += 1

        if created:
            db.flush()
        return created, imported

    # ------------------------------------------------------------
    # 解析分发
    # ------------------------------------------------------------

    @staticmethod
    def _parse(fmt: str, root: Path) -> ParseResult:
        if fmt in ("yolo", "yolo-seg"):
            return ImportService._parse_yolo(root)
        if fmt == "coco":
            return ImportService._parse_coco(root)
        if fmt == "voc":
            return ImportService._parse_voc(root)
        return ImportService._parse_labelme(root)

    @staticmethod
    def _parse_yolo(root: Path) -> ParseResult:
        """YOLO：labels/*.txt + classes.txt / data.yaml 的类别名（4 列=框，≥6 列=多边形）。"""
        result = ParseResult()
        names = ImportService._yolo_names(root)
        if not names:
            raise AppError(
                ErrorCode.IMPORT_FORMAT_UNSUPPORTED,
                "YOLO 导入缺少类别名（请提供 classes.txt 或 data.yaml 的 names）",
            )

        label_files = sorted(root.rglob("*.txt"))
        label_files = [
            path
            for path in label_files
            if path.name.lower() not in ("classes.txt", "requirements.txt")
            and "images" not in path.relative_to(root).parts
        ]
        if not label_files:
            result.warnings.append("包内未找到 YOLO 标注文件（*.txt）")

        for path in label_files:
            origin = path.relative_to(root).as_posix()
            for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                parts = line.split()
                if not parts:
                    continue
                try:
                    class_index = int(parts[0])
                    coords = [float(value) for value in parts[1:]]
                except ValueError:
                    result.warnings.append(f"标注行无法解析，已跳过：{origin}:{line_no}")
                    continue
                if class_index < 0 or class_index >= len(names):
                    result.warnings.append(f"类别索引越界，已跳过：{origin}:{line_no}")
                    continue
                if len(coords) == 4:
                    result.labels.append(
                        RawLabel(
                            stem=path.stem,
                            category=names[class_index],
                            shape_type="box",
                            geometry=coords,
                            origin=origin,
                        )
                    )
                elif len(coords) >= 6 and len(coords) % 2 == 0:
                    points = [[coords[index], coords[index + 1]] for index in range(0, len(coords), 2)]
                    result.labels.append(
                                RawLabel(
                                    stem=path.stem,
                                    category=names[class_index],
                                    shape_type="polygon",
                                    geometry=points,
                                    origin=origin,
                                )
                    )
                else:
                    result.warnings.append(f"坐标维度不支持，已跳过：{origin}:{line_no}")
        return result

    @staticmethod
    def _yolo_names(root: Path) -> list[str]:
        """从 classes.txt / *.names / data.yaml 读取类别名。"""
        for path in sorted(root.rglob("classes.txt")):
            lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()]
            names = [line for line in lines if line]
            if names:
                return names
        for path in sorted(root.rglob("*.names")):
            lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()]
            names = [line for line in lines if line]
            if names:
                return names
        for path in sorted(list(root.rglob("*.yaml")) + list(root.rglob("*.yml"))):
            names = ImportService._names_from_yaml(path.read_text(encoding="utf-8", errors="ignore"))
            if names:
                return names
        return []

    @staticmethod
    def _names_from_yaml(text: str) -> list[str]:
        """极简 YAML 解析：只取 ``names:`` 的列表或映射形式。"""
        lines = text.splitlines()
        names: list[str] = []
        started = False
        for line in lines:
            stripped = line.strip()
            if not started:
                if stripped.startswith("names:"):
                    started = True
                    inline = stripped[len("names:") :].strip()
                    if inline.startswith("[") and inline.endswith("]"):
                        return [
                            item.strip().strip("'\"")
                            for item in inline.strip("[]").split(",")
                            if item.strip()
                        ]
                continue
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("- "):
                names.append(stripped[2:].strip().strip("'\""))
            elif ":" in stripped and stripped.split(":", 1)[0].strip().isdigit():
                names.append(stripped.split(":", 1)[1].strip().strip("'\""))
            elif not line.startswith((" ", "\t")):
                break
        return names

    @staticmethod
    def _parse_coco(root: Path) -> ParseResult:
        """COCO JSON：images / annotations / categories。"""
        result = ParseResult()
        candidates = [
            path
            for path in sorted(root.rglob("*.json"))
            if path.name not in ("classes.txt",)
        ]
        payload: dict[str, Any] | None = None
        source_path: Path | None = None
        for path in candidates:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(data, dict) and {"images", "annotations", "categories"} <= set(data):
                payload, source_path = data, path
                break
        if payload is None or source_path is None:
            raise AppError(ErrorCode.IMPORT_FORMAT_UNSUPPORTED, "未找到 COCO 标注 JSON")

        origin = source_path.relative_to(root).as_posix()
        category_name = {
            int(item["id"]): str(item.get("name", item["id"])) for item in payload["categories"]
        }
        image_meta: dict[int, dict[str, Any]] = {}
        for item in payload["images"]:
            image_id = int(item["id"])
            image_meta[image_id] = item
            stem = Path(str(item.get("file_name", ""))).stem
            if stem and item.get("width") and item.get("height"):
                result.dims[stem.lower()] = (int(item["width"]), int(item["height"]))

        for item in payload["annotations"]:
            image_id = int(item.get("image_id", 0))
            meta = image_meta.get(image_id)
            if meta is None:
                result.warnings.append(f"标注指向未知图片，已跳过：annotation={item.get('id')}")
                continue
            width, height = int(meta.get("width") or 0), int(meta.get("height") or 0)
            if width <= 0 or height <= 0:
                result.warnings.append(f"图片尺寸缺失，已跳过：annotation={item.get('id')}")
                continue
            stem = Path(str(meta.get("file_name", ""))).stem
            name = category_name.get(int(item.get("category_id", -1)), "")
            if not name:
                result.warnings.append(f"类别未知，已跳过：annotation={item.get('id')}")
                continue

            segmentation = item.get("segmentation")
            if (
                isinstance(segmentation, list)
                and segmentation
                and isinstance(segmentation[0], list)
                and len(segmentation[0]) >= 6
            ):
                flat = [float(value) for value in segmentation[0]]
                points = [
                    [flat[index] / width, flat[index + 1] / height] for index in range(0, len(flat) - 1, 2)
                ]
                result.labels.append(
                    RawLabel(stem=stem, category=name, shape_type="polygon", geometry=points, origin=origin)
                )
                continue

            bbox = item.get("bbox")
            if not isinstance(bbox, list) or len(bbox) != 4:
                result.warnings.append(f"bbox 缺失，已跳过：annotation={item.get('id')}")
                continue
            x, y, w, h = (float(value) for value in bbox)
            result.labels.append(
                RawLabel(
                    stem=stem,
                    category=name,
                    shape_type="box",
                    geometry=[(x + w / 2) / width, (y + h / 2) / height, w / width, h / height],
                    origin=origin,
                )
            )
        return result

    @staticmethod
    def _parse_voc(root: Path) -> ParseResult:
        """Pascal VOC XML：size + object/bndbox。"""
        result = ParseResult()
        files = sorted(root.rglob("*.xml"))
        if not files:
            result.warnings.append("包内未找到 VOC 标注文件（*.xml）")

        for path in files:
            origin = path.relative_to(root).as_posix()
            try:
                tree = ElementTree.parse(path)
            except ElementTree.ParseError:
                result.warnings.append(f"XML 解析失败，已跳过：{origin}")
                continue
            node = tree.getroot()
            if node.tag != "annotation":
                continue
            filename = (node.findtext("filename") or path.stem).strip()
            stem = Path(filename).stem
            width = int(float(node.findtext("size/width") or 0))
            height = int(float(node.findtext("size/height") or 0))
            if width > 0 and height > 0:
                result.dims[stem.lower()] = (width, height)

            for obj in node.findall("object"):
                name = (obj.findtext("name") or "").strip()
                if not name:
                    continue
                if width <= 0 or height <= 0:
                    result.warnings.append(f"图片尺寸缺失，已跳过：{origin}")
                    continue
                xmin = float(obj.findtext("bndbox/xmin") or 0)
                ymin = float(obj.findtext("bndbox/ymin") or 0)
                xmax = float(obj.findtext("bndbox/xmax") or 0)
                ymax = float(obj.findtext("bndbox/ymax") or 0)
                box_w, box_h = xmax - xmin, ymax - ymin
                if box_w <= 0 or box_h <= 0:
                    result.warnings.append(f"非法 bndbox，已跳过：{origin}")
                    continue
                result.labels.append(
                    RawLabel(
                        stem=stem,
                        category=name,
                        shape_type="box",
                        geometry=[
                            (xmin + xmax) / 2 / width,
                            (ymin + ymax) / 2 / height,
                            box_w / width,
                            box_h / height,
                        ],
                        origin=origin,
                    )
                )
        return result

    @staticmethod
    def _parse_labelme(root: Path) -> ParseResult:
        """LabelMe JSON：shapes(rectangle/polygon) + imageWidth/imageHeight。"""
        result = ParseResult()
        files = sorted(root.rglob("*.json"))
        if not files:
            result.warnings.append("包内未找到 LabelMe 标注文件（*.json）")

        for path in files:
            origin = path.relative_to(root).as_posix()
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not isinstance(data, dict) or "shapes" not in data:
                continue

            width = int(data.get("imageWidth") or 0)
            height = int(data.get("imageHeight") or 0)
            stem = Path(str(data.get("imagePath") or path.stem)).stem
            if width > 0 and height > 0:
                result.dims[stem.lower()] = (width, height)
            if width <= 0 or height <= 0:
                result.warnings.append(f"LabelMe 缺少图像尺寸，已跳过：{origin}")
                continue

            for shape in data["shapes"]:
                label = str(shape.get("label") or "").strip()
                points = shape.get("points") or []
                shape_type = str(shape.get("shape_type") or "polygon")
                if not label or len(points) < 2:
                    continue
                if shape_type == "rectangle" or len(points) == 2:
                    (x1, y1), (x2, y2) = points[0], points[1]
                    box_w, box_h = abs(float(x2) - float(x1)), abs(float(y2) - float(y1))
                    if box_w <= 0 or box_h <= 0:
                        continue
                    geometry = [
                        (float(x1) + float(x2)) / 2 / width,
                        (float(y1) + float(y2)) / 2 / height,
                        box_w / width,
                        box_h / height,
                    ]
                    result.labels.append(
                        RawLabel(
                            stem=stem,
                            category=label,
                            shape_type="box",
                            geometry=geometry,
                            origin=origin,
                        )
                    )
                else:
                    polygon = [[float(point[0]) / width, float(point[1]) / height] for point in points]
                    result.labels.append(
                        RawLabel(
                            stem=stem,
                            category=label,
                            shape_type="polygon",
                            geometry=polygon,
                            origin=origin,
                        )
                    )
        return result

    # ------------------------------------------------------------
    # 几何归一
    # ------------------------------------------------------------

    @staticmethod
    def _dims_of(image: Image, hint: tuple[int, int] | None) -> tuple[int, int]:
        """优先用库内尺寸，缺失时回退解析提示 / 磁盘探测。"""
        if image.width > 0 and image.height > 0:
            return image.width, image.height
        if hint and hint[0] > 0 and hint[1] > 0:
            return hint
        try:
            from PIL import Image as PILImage

            with PILImage.open(image.file_path) as handle:
                return handle.size
        except Exception:  # noqa: BLE001 - 探测失败交由调用方跳过
            return 0, 0

    @staticmethod
    def _normalize_geometry(
        label: RawLabel,
        image: Image,
        dims: tuple[int, int],
        warnings: list[str],
    ) -> list[Any] | None:
        """几何裁剪到 [0,1] 并校验有效性。"""
        width, height = dims
        if width <= 0 or height <= 0:
            warnings.append(f"图片尺寸不可用，已跳过：{image.filename}")
            return None
        if label.shape_type == "box":
            if len(label.geometry) != 4:
                warnings.append(f"框坐标维度异常，已跳过：{label.origin}")
                return None
            xc, yc, box_w, box_h = (float(value) for value in label.geometry)
            if box_w <= 0 or box_h <= 0:
                warnings.append(f"非法框尺寸，已跳过：{label.origin}")
                return None
            return [
                round(min(1.0, max(0.0, xc)), 6),
                round(min(1.0, max(0.0, yc)), 6),
                round(min(1.0, box_w), 6),
                round(min(1.0, box_h), 6),
            ]

        points = [
            [round(min(1.0, max(0.0, float(p[0]))), 6), round(min(1.0, max(0.0, float(p[1]))), 6)]
            for p in label.geometry
            if isinstance(p, list) and len(p) >= 2
        ]
        if len(points) < 3:
            warnings.append(f"多边形顶点不足，已跳过：{label.origin}")
            return None
        return points
