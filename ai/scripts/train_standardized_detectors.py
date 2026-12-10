#!/usr/bin/env python3
"""Train, validate and export candidate anchor and handwriting detectors."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[2]


def metrics(result) -> dict[str, float | None]:
    values = result.results_dict
    return {
        "precision": float(values.get("metrics/precision(B)")) if values.get("metrics/precision(B)") is not None else None,
        "recall": float(values.get("metrics/recall(B)")) if values.get("metrics/recall(B)") is not None else None,
        "map50": float(values.get("metrics/mAP50(B)")) if values.get("metrics/mAP50(B)") is not None else None,
        "map50_95": float(values.get("metrics/mAP50-95(B)")) if values.get("metrics/mAP50-95(B)") is not None else None,
    }


def train_one(name: str, data: Path, output: Path, epochs: int, imgsz: int, batch: int, seed: int) -> dict:
    started = time.time()
    model = YOLO("yolo11n-obb.pt")
    model.train(
        data=str(data),
        project=str(output / "ultralytics"),
        name=name,
        exist_ok=True,
        epochs=epochs,
        patience=20,
        imgsz=imgsz,
        batch=batch,
        device=0,
        workers=4,
        cache=False,
        amp=True,
        seed=seed,
        deterministic=True,
        optimizer="AdamW",
        lr0=0.001,
        lrf=0.01,
        weight_decay=0.0005,
        cos_lr=True,
        close_mosaic=12,
        degrees=4.0,
        translate=0.04,
        scale=0.12,
        shear=1.5,
        perspective=0.0003,
        fliplr=0.0,
        flipud=0.0,
        hsv_h=0.01,
        hsv_s=0.18,
        hsv_v=0.18,
        mosaic=0.20,
        mixup=0.0,
    )
    best_path = output / "ultralytics" / name / "weights/best.pt"
    best = YOLO(str(best_path))
    validation = best.val(data=str(data), split="val", imgsz=imgsz, batch=batch, device=0)
    test = best.val(data=str(data), split="test", imgsz=imgsz, batch=batch, device=0)
    exported = Path(best.export(format="onnx", imgsz=imgsz, opset=17, simplify=True, dynamic=False, batch=1, device=0))
    candidate = output / "candidates" / f"{name}.onnx"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_bytes(exported.read_bytes())
    return {
        "name": name,
        "data": str(data),
        "checkpoint": str(best_path),
        "candidate_onnx": str(candidate),
        "imgsz": imgsz,
        "epochs_requested": epochs,
        "elapsed_seconds": time.time() - started,
        "validation": metrics(validation),
        "test": metrics(test),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset/prepared/standardized_form1")
    parser.add_argument("--output", type=Path, default=ROOT / "ai/runs/standardized_pipeline")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--only", choices=("both", "anchors", "handwriting"), default="both")
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.dataset = args.dataset.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    report_path = args.output / "detector_metrics.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    if args.only in {"both", "anchors"}:
        report["anchors"] = train_one(
            "standardized_anchors",
            args.dataset / "anchors/dataset.yaml",
            args.output,
            args.epochs,
            960,
            6,
            20261117,
        )
    if args.only in {"both", "handwriting"}:
        report["handwriting"] = train_one(
            "standardized_handwriting",
            args.dataset / "handwriting/dataset.yaml",
            args.output,
            args.epochs,
            1280,
            4,
            20261118,
        )
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
