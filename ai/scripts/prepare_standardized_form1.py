#!/usr/bin/env python3
"""Prepare leakage-safe, camera-domain, standardized Form 1 detector and OCR data."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import yaml

from document_standardization import (
    CANONICAL_HEIGHT,
    CANONICAL_WIDTH,
    camera_augment,
    load_bgr,
    rectify_known_form,
    transform_points,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = Path(
    "/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/"
    "data/forms/01_pregnancy_postpartum_monitoring"
)
DEFAULT_OUTPUT = ROOT / "dataset/prepared/standardized_form1"
SEED = 20261117
ANCHORS = [
    ("form_number", (0.084, 0.119, 0.176, 0.133)),
    ("region", (0.084, 0.160, 0.140, 0.174)),
    ("province", (0.537, 0.160, 0.611, 0.174)),
    ("health_facility_name", (0.083, 0.202, 0.296, 0.218)),
    ("health_facility_type", (0.083, 0.245, 0.300, 0.261)),
    ("facility_mobility", (0.166, 0.379, 0.447, 0.396)),
    ("patient_full_name", (0.083, 0.445, 0.278, 0.463)),
    ("high_risk_pregnancy", (0.122, 0.521, 0.340, 0.539)),
    ("risk_factors", (0.098, 0.547, 0.381, 0.566)),
    ("other_risk_factors", (0.483, 0.663, 0.601, 0.681)),
]


def split_for(filename: str) -> str:
    bucket = int(Path(filename).stem.rsplit("_", 1)[-1]) % 10
    return "test" if bucket == 0 else "val" if bucket == 1 else "train"


def rectangle(box: tuple[float, float, float, float], width: int, height: int) -> np.ndarray:
    left, top, right, bottom = box
    return np.float32(
        [[left * width, top * height], [right * width, top * height], [right * width, bottom * height], [left * width, bottom * height]]
    )


def canonical_field_points(field: dict, source_width: int, source_height: int, homography: np.ndarray) -> np.ndarray | None:
    box = field.get("bbox")
    if not box:
        return None
    return transform_points(rectangle(tuple(box), source_width, source_height), np.linalg.inv(homography))


def visible(points: np.ndarray, margin: float = 2.0) -> bool:
    return bool(
        np.all(points[:, 0] >= margin)
        and np.all(points[:, 1] >= margin)
        and np.all(points[:, 0] < CANONICAL_WIDTH - margin)
        and np.all(points[:, 1] < CANONICAL_HEIGHT - margin)
    )


def obb_line(class_id: int, points: np.ndarray) -> str:
    normalized = points / np.float32([CANONICAL_WIDTH, CANONICAL_HEIGHT])
    return f"{class_id} " + " ".join(f"{value:.8f}" for value in normalized.reshape(-1))


def link(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.output.exists():
        if not args.overwrite:
            raise SystemExit(f"Refusing to overwrite {args.output}; pass --overwrite")
        shutil.rmtree(args.output)

    records = [json.loads(line) for line in (args.source / "annotations.jsonl").read_text(encoding="utf-8").splitlines()]
    layout = {item["key"]: item for item in json.loads((args.source / "field_layout.json").read_text(encoding="utf-8"))}
    if args.limit:
        records = records[: args.limit]
    counts: Counter[str] = Counter()
    ocr_records: list[dict] = []
    evaluation_records: list[dict] = []
    metadata = []
    for record in records:
        if record.get("language") not in {"en", "fr"}:
            counts["skipped_non_latin"] += 1
            continue
        filename = record["image_filename"]
        source = load_bgr(args.source / "images" / filename)
        source_height, source_width = source.shape[:2]
        homography = np.asarray(record["distortions"]["homography"], dtype=np.float64)
        canonical = rectify_known_form(source, homography.tolist())
        canonical_fields = {
            field_id: rectangle(tuple(layout[field_id]["box"]), CANONICAL_WIDTH, CANONICAL_HEIGHT)
            for field_id in record.get("fields", {})
            if field_id in layout and layout[field_id].get("box")
        }
        split = split_for(filename)
        variants = (("full", False), ("partial", True))
        for variant_index, (variant_name, partial) in enumerate(variants):
            rng = np.random.default_rng(SEED + int(Path(filename).stem.rsplit("_", 1)[-1]) * 17 + variant_index)
            camera_image, camera_transform = camera_augment(canonical, rng, partial)
            # Training must see the same canonicalized domain as production. Undo the
            # simulated camera projection exactly; clipped areas remain white because
            # they were never present in the camera frame.
            image = cv2.warpPerspective(
                camera_image,
                np.linalg.inv(camera_transform),
                (CANONICAL_WIDTH, CANONICAL_HEIGHT),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(255, 255, 255),
            )
            stem = f"{Path(filename).stem}__{variant_name}"
            anchor_image = args.output / "anchors/images" / split / f"{stem}.jpg"
            anchor_image.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(anchor_image), image, [cv2.IMWRITE_JPEG_QUALITY, 94]):
                raise RuntimeError(f"Unable to write {anchor_image}")
            handwriting_image = args.output / "handwriting/images" / split / anchor_image.name
            link(anchor_image, handwriting_image)

            anchor_labels = []
            for class_id, (_, box) in enumerate(ANCHORS):
                canonical_points = rectangle(box, CANONICAL_WIDTH, CANONICAL_HEIGHT)
                camera_points = transform_points(canonical_points, camera_transform)
                if visible(camera_points):
                    anchor_labels.append(obb_line(class_id, canonical_points))
            anchor_label = args.output / "anchors/labels" / split / f"{stem}.txt"
            anchor_label.parent.mkdir(parents=True, exist_ok=True)
            anchor_label.write_text("\n".join(anchor_labels) + ("\n" if anchor_labels else ""), encoding="utf-8")

            handwriting_labels = []
            visible_fields: dict[str, list[float]] = {}
            for field_id, field in record.get("fields", {}).items():
                text = str(field.get("rendered_text", "")).strip()
                points = canonical_fields.get(field_id)
                if not text or points is None or field.get("kind") != "text":
                    continue
                camera_points = transform_points(points, camera_transform)
                if not visible(camera_points):
                    continue
                handwriting_labels.append(obb_line(0, points))
                minimum = points.min(axis=0) / np.float32([CANONICAL_WIDTH, CANONICAL_HEIGHT])
                maximum = points.max(axis=0) / np.float32([CANONICAL_WIDTH, CANONICAL_HEIGHT])
                visible_fields[field_id] = [float(minimum[0]), float(minimum[1]), float(maximum[0]), float(maximum[1])]
            facility_type = record.get("fields", {}).get("health_facility_type", {})
            if facility_type.get("canonical_value") == "OTHER" and layout["health_facility_type"].get("note_box"):
                points = rectangle(tuple(layout["health_facility_type"]["note_box"]), CANONICAL_WIDTH, CANONICAL_HEIGHT)
                camera_points = transform_points(points, camera_transform)
                if visible(camera_points):
                    handwriting_labels.append(obb_line(0, points))
            handwriting_label = args.output / "handwriting/labels" / split / f"{stem}.txt"
            handwriting_label.parent.mkdir(parents=True, exist_ok=True)
            handwriting_label.write_text("\n".join(handwriting_labels) + ("\n" if handwriting_labels else ""), encoding="utf-8")
            metadata.append(
                {
                    "image": anchor_image.relative_to(args.output).as_posix(),
                    "split": split,
                    "variant": variant_name,
                    "anchors": len(anchor_labels),
                    "handwriting": len(handwriting_labels),
                }
            )
            counts[f"{split}_{variant_name}"] += 1
            counts["anchor_boxes"] += len(anchor_labels)
            counts["handwriting_boxes"] += len(handwriting_labels)

            evaluation = json.loads(json.dumps(record))
            evaluation["image_filename"] = anchor_image.name
            evaluation["standardization_variant"] = variant_name
            evaluation["prepared_split"] = split
            for field_id, field in evaluation.get("fields", {}).items():
                field["bbox"] = visible_fields.get(field_id)
                canonical_points = canonical_fields.get(field_id)
                field["in_view"] = bool(
                    canonical_points is not None and visible(transform_points(canonical_points, camera_transform))
                )
            evaluation_records.append(evaluation)

            if not partial:
                ocr_image = args.output / "ocr_source/images" / anchor_image.name
                link(anchor_image, ocr_image)
                updated = json.loads(json.dumps(record))
                updated["image_filename"] = anchor_image.name
                updated["distortions"] = {"profile": "standardized_camera", "homography": np.eye(3).tolist()}
                for field_id, field in updated.get("fields", {}).items():
                    field["bbox"] = visible_fields.get(field_id)
                ocr_records.append(updated)

    for detector, names in (("anchors", {index: name for index, (name, _) in enumerate(ANCHORS)}), ("handwriting", {0: "handwriting_line"})):
        dataset = {
            "path": str((args.output / detector).resolve()),
            "train": "images/train",
            "val": "images/val",
            "test": "images/test",
            "names": names,
        }
        (args.output / detector / "dataset.yaml").write_text(yaml.safe_dump(dataset, sort_keys=False), encoding="utf-8")
    (args.output / "ocr_source/annotations.jsonl").write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in ocr_records), encoding="utf-8"
    )
    (args.output / "metadata.jsonl").write_text(
        "".join(json.dumps(item) + "\n" for item in metadata), encoding="utf-8"
    )
    (args.output / "evaluation_annotations.jsonl").write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in evaluation_records), encoding="utf-8"
    )
    summary = {
        "source": str(args.source),
        "output": str(args.output),
        "seed": SEED,
        "languages": ["en", "fr"],
        "variants": ["full", "partial_zoom_clipped"],
        "canonical_size": [CANONICAL_WIDTH, CANONICAL_HEIGHT],
        "counts": dict(counts),
        "ocr_pages": len(ocr_records),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
