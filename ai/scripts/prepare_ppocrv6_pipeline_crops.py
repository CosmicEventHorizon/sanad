#!/usr/bin/env python3
"""Build a PP-OCRv6 dataset from production-style handwriting detector crops."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import unicodedata
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from diagnose_android_pipeline import Detection, hungarian, load_image, rectify_detection, run_detector


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = Path(
    "/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/"
    "data/forms/01_pregnancy_postpartum_monitoring"
)
DEFAULT_DETECTOR = Path(
    "/home/anon/sanad/ai/pretrained/handwriting.onnx"
)
OUTPUT = ROOT / "dataset/prepared/ppocrv6_recognition"
DICTIONARY = ROOT / ".tools/PaddleOCR/ppocr/utils/dict/ppocrv6_dict.txt"
MAX_TEXT_LENGTH = 40


def normalized_text(value: str) -> str:
    text = unicodedata.normalize("NFC", value)
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    return " ".join(text.replace("\t", " ").replace("\n", " ").split())


def split_for(group: str) -> str:
    bucket = int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) % 100
    return "train" if bucket < 80 else "val" if bucket < 90 else "test"


def ground_truth_detection(box: list[float], width: int, height: int) -> Detection:
    left, top, right, bottom = box
    return Detection(
        center_x=(left + right) * width / 2,
        center_y=(top + bottom) * height / 2,
        width=(right - left) * width,
        height=(bottom - top) * height,
        angle=0.0,
        confidence=1.0,
    )


def overlap(first: Detection, second: Detection) -> float:
    left = max(first.center_x - first.width / 2, second.center_x - second.width / 2)
    top = max(first.center_y - first.height / 2, second.center_y - second.height / 2)
    right = min(first.center_x + first.width / 2, second.center_x + second.width / 2)
    bottom = min(first.center_y + first.height / 2, second.center_y + second.height / 2)
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    union = first.width * first.height + second.width * second.height - intersection
    return intersection / union if union else 0.0


def match_fields(fields: list[tuple[str, str, Detection]], detections: list[Detection]) -> list[int]:
    if not fields:
        return []
    costs = np.full((len(fields), len(detections) + len(fields)), 2.5, dtype=np.float64)
    for row, (_, _, truth) in enumerate(fields):
        for column, detected in enumerate(detections):
            dx = (detected.center_x - truth.center_x) / max(truth.width, 1.0)
            dy = (detected.center_y - truth.center_y) / max(truth.height, 1.0)
            center_distance = math.hypot(dx, dy)
            costs[row, column] = center_distance + (1.0 - overlap(truth, detected))
    assignment = hungarian(costs)
    return [column if 0 <= column < len(detections) and costs[row, column] < 2.5 else -1 for row, column in enumerate(assignment)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--detector", type=Path, default=DEFAULT_DETECTOR)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--confidence", type=float, default=0.15)
    parser.add_argument("--padding", type=float, default=0.15)
    args = parser.parse_args()

    output = args.output
    if output.exists():
        raise SystemExit(f"Refusing to overwrite prepared dataset: {output}")
    if not DICTIONARY.exists():
        raise FileNotFoundError(DICTIONARY)

    session = ort.InferenceSession(str(args.detector), providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
    input_size = int(session.get_inputs()[0].shape[-1])
    config = {
        "input": {"width": input_size},
        "confidence_threshold": args.confidence,
        "iou_threshold": 0.45,
        "maximum_detections": 150,
    }
    rows: dict[str, list[dict[str, str]]] = {split: [] for split in ("train", "val", "test")}
    stats: Counter[str] = Counter()
    annotations = args.source / "annotations.jsonl"
    lines = annotations.read_text(encoding="utf-8").splitlines()
    for line in lines[: args.limit]:
        page = json.loads(line)
        if page.get("language") not in {"en", "fr"}:
            stats["skipped_non_latin"] += 1
            continue
        image_path = args.source / "images" / page["image_filename"]
        image = load_image(image_path)
        height, width = image.shape[:2]
        detections, _, _ = run_detector(image, session, config, 1)
        fields: list[tuple[str, str, Detection]] = []
        for field_id, field in page.get("fields", {}).items():
            label = normalized_text(str(field.get("rendered_text", "")))
            if field.get("kind") != "text" or not label or not any(char.isalnum() for char in label):
                continue
            if len(label) > MAX_TEXT_LENGTH or not field.get("bbox"):
                stats["skipped_invalid_label"] += 1
                continue
            fields.append((field_id, label, ground_truth_detection(field["bbox"], width, height)))
        assignment = match_fields(fields, detections)
        split = split_for(page["image_filename"])
        for (field_id, label, _), detection_index in zip(fields, assignment):
            if detection_index < 0:
                stats["unmatched_fields"] += 1
                continue
            crop, _ = rectify_detection(image, detections[detection_index], args.padding)
            relative = Path("images") / split / f"{Path(page['image_filename']).stem}__{field_id}.png"
            destination = output / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(destination), crop):
                raise RuntimeError(f"Failed to write {destination}")
            rows[split].append(
                {
                    "file_name": relative.as_posix(),
                    "text": label,
                    "group_key": page["image_filename"],
                    "source_kind": "production_pipeline_yolo_crop",
                }
            )
            stats["matched_fields"] += 1
        stats["pages"] += 1
        stats["detections"] += len(detections)

    dictionary = set(DICTIONARY.read_text(encoding="utf-8").splitlines()) | {" "}
    unsupported = sorted({character for split_rows in rows.values() for row in split_rows for character in row["text"] if character not in dictionary})
    if unsupported:
        raise RuntimeError(f"Labels contain characters missing from PP-OCRv6 dictionary: {unsupported}")

    for split, split_rows in rows.items():
        (output / f"shared_{split}.txt").write_text(
            "".join(f"{row['file_name']}\t{row['text']}\n" for row in split_rows), encoding="utf-8"
        )
        with (output / f"shared_{split}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["file_name", "text", "group_key", "source_kind"])
            writer.writeheader()
            writer.writerows(split_rows)

    report = {
        "source": str(args.source),
        "detector": str(args.detector),
        "languages": ["en", "fr"],
        "form_ids": ["01_pregnancy_postpartum_monitoring"],
        "crop_method": "production handwriting YOLO OBB with Android-equivalent padding",
        "confidence_threshold": args.confidence,
        "padding": args.padding,
        "detector_input_size": input_size,
        "splits": {split: len(split_rows) for split, split_rows in rows.items()},
        "stats": dict(stats),
        "unsupported_characters": unsupported,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
