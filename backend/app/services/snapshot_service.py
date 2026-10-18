"""数据集不可变快照服务（规格 §6.2 / §10.9 / F-P0-07）。

指纹口径（可复现基线）：
- **文件级**：素材文件内容 SHA-256 + 标注集合规范化 JSON 的 SHA-256；
- **整体级**：``markflow-snapshot-v1`` 头部 + 按文件名排序的
  ``文件名|文件指纹|标注指纹|划分|金标准标记`` 逐行拼接后取 SHA-256。

manifest（含文件清单/类别/统计）落盘至
``storage/projects/{pid}/datasets/{did}/.markflow/snapshots/v{version}/manifest.json``，
数据库 ``dataset_snapshot`` 仅存指纹与路径索引（规格 §12 存储分工）。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.storage import snapshot_dir
from app.models.annotation import Annotation
from app.models.dataset import Category, Dataset, Image
from app.models.snapshot import DatasetSnapshot
from app.schemas.snapshot import SnapshotDetailOut, SnapshotOut
from app.utils.hashing import file_sha256, sha256_hex

# 标签 schema 版本（类别改名/合并时递增，规格 §6.3）
SNAPSHOT_SCHEMA_VERSION = 1


def _canonical(value: Any) -> str:
    """规范化 JSON 字符串（键排序、无多余空白），保证指纹跨语言稳定。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class SnapshotService:
    """数据集快照领域服务。"""

    @staticmethod
    def create(
        dataset: Dataset,
        user_id: int,
        db: Session,
        note: str | None = None,
    ) -> SnapshotDetailOut:
        """创建不可变快照（版本自增），落盘 manifest 并写库。"""
        current_max = db.scalar(
            select(func.max(DatasetSnapshot.version)).where(
                DatasetSnapshot.dataset_id == dataset.id
            )
        )
        version = (current_max or 0) + 1
        manifest = SnapshotService.build_manifest(dataset, user_id, version, note, db)

        target: Path = snapshot_dir(dataset.project_id, dataset.id, version) / "manifest.json"
        target.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        snapshot = DatasetSnapshot(
            dataset_id=dataset.id,
            version=version,
            fingerprint=manifest["fingerprint"],
            file_fingerprints_json=manifest["fingerprints"],
            schema_version=SNAPSHOT_SCHEMA_VERSION,
            manifest_path=str(target),
            created_by=user_id,
        )
        db.add(snapshot)
        db.commit()
        db.refresh(snapshot)
        return SnapshotService._to_detail(snapshot, manifest)

    @staticmethod
    def build_manifest(
        dataset: Dataset,
        user_id: int,
        version: int,
        note: str | None,
        db: Session,
    ) -> dict[str, Any]:
        """构建快照 manifest（不落盘、不写库，便于导出前复用）。"""
        images = (
            db.execute(
                select(Image)
                .where(Image.dataset_id == dataset.id, Image.deleted_at.is_(None))
                .order_by(Image.id)
            )
            .scalars()
            .all()
        )
        annotations = (
            db.execute(
                select(Annotation)
                .join(Image, Image.id == Annotation.image_id)
                .where(Image.dataset_id == dataset.id, Image.deleted_at.is_(None))
                .order_by(Annotation.id)
            )
            .scalars()
            .all()
        )

        by_image: dict[int, list[Annotation]] = {}
        for ann in annotations:
            by_image.setdefault(ann.image_id, []).append(ann)

        entries: list[dict[str, Any]] = []
        fingerprints: dict[str, dict[str, str | None]] = {}
        for image in images:
            file_sha = (
                file_sha256(image.file_path)
                if image.file_path and Path(image.file_path).exists()
                else None
            )
            payload = sorted(
                (
                    {
                        "category": ann.category.name if ann.category else str(ann.category_id),
                        "shape_type": ann.shape_type,
                        "geometry": ann.geometry_json,
                        "confidence": ann.confidence,
                        "source": ann.source,
                        "hidden": ann.hidden,
                        "noise_state": ann.noise_state,
                    }
                    for ann in by_image.get(image.id, [])
                ),
                key=_canonical,
            )
            ann_sha = sha256_hex(_canonical(payload)) if payload else None
            entries.append(
                {
                    "image_id": image.id,
                    "filename": image.filename,
                    "file_size": image.file_size,
                    "width": image.width,
                    "height": image.height,
                    "split": image.split,
                    "is_golden": bool(image.is_golden),
                    "file_sha256": file_sha,
                    "annotation_sha256": ann_sha,
                    "annotation_count": len(payload),
                }
            )
            fingerprints[str(image.id)] = {
                "filename": image.filename,
                "file": file_sha,
                "annotation": ann_sha,
            }

        ordered = sorted(entries, key=lambda item: (item["filename"], item["image_id"]))
        lines = [
            f"{item['filename']}|{item['file_sha256'] or '-'}|{item['annotation_sha256'] or '-'}"
            f"|{item['split']}|{int(item['is_golden'])}"
            for item in ordered
        ]
        overall = sha256_hex(
            "\n".join(
                [
                    f"markflow-snapshot-v1|dataset={dataset.id}|schema={SNAPSHOT_SCHEMA_VERSION}",
                    *lines,
                ]
            )
        )

        categories = (
            db.execute(
                select(Category)
                .where(Category.project_id == dataset.project_id, Category.deleted_at.is_(None))
                .order_by(Category.id)
            )
            .scalars()
            .all()
        )

        return {
            "snapshot": {
                "dataset_id": dataset.id,
                "version": version,
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "note": note,
                "created_by": user_id,
                "created_at": datetime.now(UTC).isoformat(),
            },
            "dataset": {
                "id": dataset.id,
                "project_id": dataset.project_id,
                "name": dataset.name,
                "kind": dataset.kind,
                "split_ratio": dataset.split_ratio,
                "status": dataset.status,
            },
            "fingerprint": overall,
            "fingerprints": {
                "algorithm": "sha256",
                "overall": overall,
                "files": fingerprints,
            },
            "counts": {
                "files": len(entries),
                "annotations": len(annotations),
                "golden": sum(1 for item in entries if item["is_golden"]),
                "missing_files": sum(1 for item in entries if item["file_sha256"] is None),
                "splits": {
                    key: sum(1 for item in entries if item["split"] == key)
                    for key in ("train", "val", "test", "none")
                },
            },
            "categories": [
                {
                    "id": category.id,
                    "name": category.name,
                    "supercategory": category.supercategory,
                    "enabled": bool(category.enabled),
                }
                for category in categories
            ],
            "files": ordered,
        }

    @staticmethod
    def list_for_dataset(dataset_id: int, db: Session) -> list[SnapshotOut]:
        """快照历史列表（版本倒序）。"""
        rows = (
            db.execute(
                select(DatasetSnapshot)
                .where(DatasetSnapshot.dataset_id == dataset_id)
                .order_by(DatasetSnapshot.version.desc())
            )
            .scalars()
            .all()
        )
        return [SnapshotService._to_out(row) for row in rows]

    @staticmethod
    def detail(snapshot_id: int, db: Session) -> SnapshotDetailOut:
        """快照详情（含 manifest；manifest 文件缺失时按库内指纹降级返回）。"""
        snapshot = db.get(DatasetSnapshot, snapshot_id)
        if snapshot is None:
            raise AppError(ErrorCode.SNAPSHOT_NOT_FOUND)

        manifest: dict[str, Any]
        path = Path(snapshot.manifest_path)
        if path.exists():
            manifest = json.loads(path.read_text(encoding="utf-8"))
        else:
            manifest = {
                "snapshot": {
                    "dataset_id": snapshot.dataset_id,
                    "version": snapshot.version,
                    "schema_version": snapshot.schema_version,
                },
                "fingerprint": snapshot.fingerprint,
                "fingerprints": snapshot.file_fingerprints_json,
                "degraded": True,
            }
        return SnapshotService._to_detail(snapshot, manifest)

    # ------------------------------------------------------------

    @staticmethod
    def _to_out(snapshot: DatasetSnapshot) -> SnapshotOut:
        return SnapshotOut(
            id=snapshot.id,
            dataset_id=snapshot.dataset_id,
            version=snapshot.version,
            fingerprint=snapshot.fingerprint,
            schema_version=snapshot.schema_version,
            manifest_path=snapshot.manifest_path,
            created_by=snapshot.created_by,
            created_at=snapshot.created_at,
        )

    @staticmethod
    def _to_detail(snapshot: DatasetSnapshot, manifest: dict[str, Any]) -> SnapshotDetailOut:
        base = SnapshotService._to_out(snapshot)
        return SnapshotDetailOut(**base.model_dump(), manifest=manifest)
