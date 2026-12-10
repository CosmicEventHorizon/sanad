#!/usr/bin/env python3
"""Compare a PP-OCRv6 ONNX export against known labels on saved pipeline crops."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from diagnose_android_pipeline import PpOcrV6, normalize_constrained_text


FIELD_MAP = {
    "form_number": "record_code",
    "region": "region",
    "province": "province",
    "health_facility_name": "health_facility_name",
    "other_risk_factors": "other_risk_factor",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("summaries", nargs="+", type=Path)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    args = parser.parse_args()

    annotations = {
        item["image_filename"]: item
        for item in map(json.loads, args.annotations.read_text(encoding="utf-8").splitlines())
    }
    recognizer = PpOcrV6(args.assets)
    total = exact = 0
    by_field: dict[str, list[int]] = {}
    errors: list[dict[str, str]] = []
    for summary_path in args.summaries:
        for report in json.loads(summary_path.read_text(encoding="utf-8")):
            image_name = Path(report["image"]).name
            annotation = annotations[image_name]
            recognized: dict[str, str] = {}
            for field in report["fields"]:
                field_id = field["field_id"]
                annotation_id = FIELD_MAP.get(field_id)
                if annotation_id is None:
                    continue
                truth = annotation["fields"][annotation_id]
                if truth["status"] != "KNOWN" or not truth.get("visible_mark", True):
                    continue
                crop_path = summary_path.parent / field["crop_path"]
                if not crop_path.exists():
                    continue
                crop = cv2.imread(str(crop_path))
                directory = "models/ppocrv6"
                prediction = recognizer.recognize(crop, directory)["text"]
                if field_id != "form_number":
                    prediction = normalize_constrained_text(field_id, prediction, recognized)
                recognized[field_id] = prediction
                expected = str(truth["canonical_value"])
                total += 1
                match = int(prediction == expected)
                exact += match
                counts = by_field.setdefault(field_id, [0, 0])
                counts[0] += match
                counts[1] += 1
                if not match:
                    errors.append({"image": image_name, "field": field_id, "expected": expected, "predicted": prediction})

    print(json.dumps({"exact": exact, "total": total, "accuracy": exact / total, "by_field": by_field, "errors": errors}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
