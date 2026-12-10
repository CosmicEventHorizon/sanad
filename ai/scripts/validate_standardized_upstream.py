#!/usr/bin/env python3
"""Fail-fast validation for standardized Form 1 images and regenerated OBB labels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


CANONICAL_WIDTH = 1654
CANONICAL_HEIGHT = 2339


def read_labels(path: Path) -> list[tuple[int, np.ndarray]]:
    labels = []
    for line in path.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if len(values) != 9:
            raise AssertionError(f"Malformed OBB in {path}: {line}")
        points = np.asarray([float(value) for value in values[1:]], dtype=np.float32).reshape(4, 2)
        if not np.all((points >= 0.0) & (points <= 1.0)):
            raise AssertionError(f"Out-of-frame OBB in {path}: {line}")
        labels.append((int(values[0]), points))
    return labels


def draw_overlay(image: np.ndarray, labels: list[tuple[int, np.ndarray]], output: Path) -> None:
    canvas = image.copy()
    for class_id, normalized in labels:
        points = np.rint(normalized * [CANONICAL_WIDTH, CANONICAL_HEIGHT]).astype(np.int32)
        cv2.polylines(canvas, [points], True, (0, 170, 0), 3, cv2.LINE_AA)
        cv2.putText(canvas, str(class_id), tuple(points[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 220), 2)
    cv2.imwrite(str(output), canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])


def ink_fraction(image: np.ndarray, normalized: np.ndarray) -> float:
    points = normalized * [CANONICAL_WIDTH, CANONICAL_HEIGHT]
    left, top = np.floor(points.min(axis=0)).astype(int)
    right, bottom = np.ceil(points.max(axis=0)).astype(int)
    crop = cv2.cvtColor(image[max(0, top):bottom, max(0, left):right], cv2.COLOR_BGR2GRAY)
    if crop.size == 0:
        return 0.0
    threshold = min(210.0, float(np.percentile(crop, 80)) - 15.0)
    return float(np.mean(crop < threshold))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    metadata = [json.loads(line) for line in (args.dataset / "metadata.jsonl").read_text().splitlines()]
    if not metadata:
        raise AssertionError("No standardized pages were generated")
    anchor_counts: dict[str, list[int]] = {"full": [], "partial": []}
    handwriting_count = 0
    nonblank_handwriting = 0
    overlay_written: set[str] = set()
    for item in metadata:
        image_path = args.dataset / item["image"]
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None or image.shape[:2] != (CANONICAL_HEIGHT, CANONICAL_WIDTH):
            raise AssertionError(f"Non-canonical image: {image_path}")
        relative = image_path.relative_to(args.dataset / "anchors/images")
        anchor_path = args.dataset / "anchors/labels" / relative.with_suffix(".txt")
        handwriting_path = args.dataset / "handwriting/labels" / relative.with_suffix(".txt")
        anchors = read_labels(anchor_path)
        handwriting = read_labels(handwriting_path)
        anchor_counts[item["variant"]].append(len(anchors))
        handwriting_count += len(handwriting)
        nonblank_handwriting += sum(ink_fraction(image, points) >= 0.01 for _, points in handwriting)
        if item["variant"] not in overlay_written:
            draw_overlay(image, anchors, args.output / f"{item['variant']}_anchor_labels.jpg")
            draw_overlay(image, handwriting, args.output / f"{item['variant']}_handwriting_labels.jpg")
            overlay_written.add(item["variant"])

    full_counts = anchor_counts["full"]
    partial_counts = anchor_counts["partial"]
    if not full_counts or min(full_counts) != 10:
        raise AssertionError(f"Every full page must have all 10 anchors: {full_counts[:20]}")
    if not partial_counts or min(partial_counts) >= 10 or max(partial_counts) < 2:
        raise AssertionError(f"Partial-page visibility filtering is not effective: {partial_counts[:20]}")
    nonblank_rate = nonblank_handwriting / max(1, handwriting_count)
    if nonblank_rate < 0.97:
        raise AssertionError(f"Handwriting labels miss visible ink too often: {nonblank_rate:.3%}")

    result = {
        "status": "passed",
        "pages": len(metadata),
        "canonical_size": [CANONICAL_WIDTH, CANONICAL_HEIGHT],
        "full_anchor_range": [min(full_counts), max(full_counts)],
        "partial_anchor_range": [min(partial_counts), max(partial_counts)],
        "handwriting_boxes": handwriting_count,
        "nonblank_handwriting_rate": nonblank_rate,
    }
    (args.output / "upstream_validation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
