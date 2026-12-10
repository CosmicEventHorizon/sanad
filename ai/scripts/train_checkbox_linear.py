#!/usr/bin/env python3
"""Train a tiny production-friendly checkbox classifier on standardized Form 1 crops."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score


ROOT = Path(__file__).resolve().parents[2]
WIDTH, HEIGHT = 1654, 2339


def absolute_box(anchor: dict, relative: list[float]) -> tuple[float, float, float, float]:
    left, top, right, bottom = anchor["canonical_anchor"]
    width, height = right - left, bottom - top
    return (
        left + relative[0] * width,
        top + relative[1] * height,
        left + relative[2] * width,
        top + relative[3] * height,
    )


def crop(image: np.ndarray, box: tuple[float, float, float, float], jitter: tuple[float, float] = (0, 0)) -> np.ndarray:
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    left += jitter[0] * width
    right += jitter[0] * width
    top += jitter[1] * height
    bottom += jitter[1] * height
    x1, y1 = max(0, round(left * WIDTH)), max(0, round(top * HEIGHT))
    x2, y2 = min(WIDTH, round(right * WIDTH)), min(HEIGHT, round(bottom * HEIGHT))
    return image[y1:y2, x1:x2]


def features(patch: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32)
    gray = (gray - gray.mean()) / max(8.0, float(gray.std()))
    blue, _, red = cv2.split(cv2.resize(patch, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32))
    chroma = np.asarray([(blue - red).mean() / 64.0, (blue - red).std() / 64.0], dtype=np.float32)
    return np.concatenate((gray.reshape(-1), chroma))


def labels(record: dict) -> dict[tuple[str, str], bool]:
    fields = record["fields"]
    selected_type = str(fields["health_facility_type"].get("canonical_value") or "").lower()
    selected_mobility = str(fields["coverage_mode"].get("canonical_value") or "").lower()
    risk_map = {"HEART_DISEASE": "cardiopathy", "HYPERTENSION": "hypertension"}
    selected_risks = {
        risk_map.get(value, value.lower()) for value in (fields["risk_factors"].get("canonical_value") or [])
    }
    result = {}
    if fields["high_risk_pregnancy"].get("status") == "KNOWN":
        result[("high_risk_pregnancy", "value")] = bool(fields["high_risk_pregnancy"]["canonical_value"])
    if fields["health_facility_type"].get("status") == "KNOWN":
        result.update({("health_facility_type", value): value == selected_type for value in ("dr", "csc", "csu", "csca", "csua")})
    if fields["coverage_mode"].get("status") == "KNOWN":
        result.update({("facility_mobility", value): value == selected_mobility for value in ("fixed", "mobile")})
    if fields["risk_factors"].get("status") == "KNOWN":
        result.update({("risk_factors", value): value in selected_risks for value in (
            "anemia", "hypertension", "diabetes", "cardiopathy", "metrorrhagia", "infection", "preeclampsia", "eclampsia"
        )})
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset/prepared/standardized_form1")
    parser.add_argument("--anchors", type=Path, default=ROOT / "app/src/main/assets/forms/pregnancy_monitoring/anchors.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    anchors = {item["field_id"]: item for item in json.loads(args.anchors.read_text())["classes"]}
    boxes = {}
    for field_id in ("health_facility_type", "facility_mobility", "risk_factors"):
        for option in anchors[field_id]["options"]:
            if not option.get("handwriting_presence"):
                boxes[(field_id, option["id"])] = absolute_box(anchors[field_id], option["relative_crop"])
    boxes[("high_risk_pregnancy", "value")] = absolute_box(
        anchors["high_risk_pregnancy"], anchors["high_risk_pregnancy"]["relative_crop"]
    )
    records = [json.loads(line) for line in (args.dataset / "evaluation_annotations.jsonl").read_text().splitlines()]
    grouped: dict[str, tuple[list[np.ndarray], list[int]]] = {split: ([], []) for split in ("train", "val", "test")}
    rng = np.random.default_rng(20261117)
    for record in records:
        if record["standardization_variant"] != "full":
            continue
        split = record["prepared_split"]
        image = cv2.imread(str(args.dataset / "anchors/images" / split / record["image_filename"]))
        expected = labels(record)
        jitters = [(0.0, 0.0)] if split != "train" else [(0.0, 0.0)] + [tuple(rng.uniform(-0.10, 0.10, 2)) for _ in range(2)]
        for key, box in boxes.items():
            if key not in expected:
                continue
            for jitter in jitters:
                patch = crop(image, box, jitter)
                if patch.size:
                    grouped[split][0].append(features(patch))
                    grouped[split][1].append(int(expected[key]))
    model = LogisticRegression(C=0.15, class_weight="balanced", max_iter=1000, random_state=20261117)
    model.fit(np.asarray(grouped["train"][0]), np.asarray(grouped["train"][1]))
    validation_probabilities = model.predict_proba(np.asarray(grouped["val"][0]))[:, 1]
    candidates = np.linspace(0.2, 0.8, 121)
    threshold = float(max(candidates, key=lambda value: balanced_accuracy_score(grouped["val"][1], validation_probabilities >= value)))
    metrics = {}
    for split in ("val", "test"):
        probabilities = model.predict_proba(np.asarray(grouped[split][0]))[:, 1]
        predictions = probabilities >= threshold
        truth = np.asarray(grouped[split][1], dtype=bool)
        metrics[split] = {
            "samples": len(truth),
            "accuracy": float(np.mean(predictions == truth)),
            "balanced_accuracy": float(balanced_accuracy_score(truth, predictions)),
            "false_positives": int(np.sum(predictions & ~truth)),
            "false_negatives": int(np.sum(~predictions & truth)),
        }
    artifact = {
        "input_size": 16,
        "threshold": threshold,
        "intercept": float(model.intercept_[0]),
        "weights": [float(value) for value in model.coef_[0]],
        "metrics": metrics,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, separators=(",", ":")) + "\n")
    print(json.dumps({"threshold": threshold, "metrics": metrics}, indent=2))


if __name__ == "__main__":
    main()
