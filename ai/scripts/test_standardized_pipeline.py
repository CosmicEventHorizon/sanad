#!/usr/bin/env python3
"""Run and score the complete standardized Android-equivalent Form 1 pipeline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import cv2
import onnxruntime as ort

from diagnose_android_pipeline import CheckboxLinearClassifier, PpOcrV6, process_form, write_html


ROOT = Path(__file__).resolve().parents[2]
FIELD_MAP = {
    "form_number": "record_code",
    "region": "region",
    "province": "province",
    "health_facility_name": "health_facility_name",
    "health_facility_type": "health_facility_type",
    "facility_mobility": "coverage_mode",
    "high_risk_pregnancy": "high_risk_pregnancy",
    "risk_factors": "risk_factors",
    "other_risk_factors": "other_risk_factor",
}
RISK_MAP = {"HEART_DISEASE": "cardiopathy"}


def normalize_expected(field_id: str, value: Any) -> Any:
    if field_id in {"health_facility_type", "facility_mobility"}:
        return str(value).lower()
    if field_id == "high_risk_pregnancy":
        return str(bool(value)).lower()
    if field_id == "risk_factors":
        return sorted(RISK_MAP.get(item, item.lower()) for item in (value or []) if item != "OTHER")
    return "" if value is None else str(value)


def matches(field_id: str, prediction: str, expected: Any) -> bool:
    if field_id == "risk_factors":
        return sorted(filter(None, prediction.split(","))) == expected
    return prediction == expected


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset/prepared/standardized_form1")
    parser.add_argument("--output", type=Path, default=ROOT / "ai/runs/standardized_pipeline/evaluation")
    parser.add_argument("--partial-limit", type=int, default=20)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    spec = json.loads((args.assets / "forms/pregnancy_monitoring/spec.json").read_text())
    anchors = json.loads((args.assets / spec["anchors"]).read_text())["classes"]
    anchor_detector = ort.InferenceSession(str(args.assets / spec["pipeline"]["anchor_detection"]["model"]))
    handwriting_detector = ort.InferenceSession(str(args.assets / spec["pipeline"]["handwriting_detection"]["model"]))
    recognizer = PpOcrV6(args.assets)
    registration_template_path = args.assets / spec["registration_template"]
    registration_template = cv2.imread(str(registration_template_path), cv2.IMREAD_COLOR)
    if registration_template is None:
        raise FileNotFoundError(registration_template_path)
    checkbox_classifier = CheckboxLinearClassifier(args.assets / spec["pipeline"]["checkbox_recognition"]["model"])
    annotations = [
        json.loads(line) for line in (args.dataset / "evaluation_annotations.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    selected = [item for item in annotations if item["prepared_split"] == "test" and item["standardization_variant"] == "full"]
    selected += [
        item
        for item in annotations
        if item["prepared_split"] == "test" and item["standardization_variant"] == "partial"
    ][: args.partial_limit]
    reports = []
    scores = {
        "full": {"fields": 0, "exact_fields": 0, "pages": 0, "exact_pages": 0, "anchors": 0},
        "partial": {"fields": 0, "exact_fields": 0, "pages": 0, "exact_pages": 0, "anchors": 0},
    }
    errors = []
    for annotation in selected:
        variant = annotation["standardization_variant"]
        image = args.dataset / "anchors/images" / annotation["prepared_split"] / annotation["image_filename"]
        report = process_form(
            image,
            args.output,
            anchor_detector,
            handwriting_detector,
            anchors,
            spec,
            recognizer,
            registration_template,
            checkbox_classifier,
        )
        reports.append(report)
        predicted = {field["field_id"]: str(field.get("value", "")) for field in report["fields"]}
        reported_fields = {field["field_id"]: field for field in report["fields"]}
        page_correct = True
        for field_id, annotation_id in FIELD_MAP.items():
            field = annotation["fields"].get(annotation_id)
            if not field or field.get("status") != "KNOWN":
                continue
            if variant == "partial" and not field.get("in_view", False):
                continue
            expected = normalize_expected(field_id, field.get("canonical_value"))
            correct = matches(field_id, predicted.get(field_id, ""), expected)
            scores[variant]["fields"] += 1
            scores[variant]["exact_fields"] += int(correct)
            page_correct &= correct
            if not correct:
                errors.append(
                    {
                        "image": annotation["image_filename"],
                        "variant": variant,
                        "field": field_id,
                        "expected": expected,
                        "predicted": predicted.get(field_id, ""),
                    }
                )
        scores[variant]["pages"] += 1
        scores[variant]["exact_pages"] += int(page_correct)
        scores[variant]["anchors"] += report["accepted_anchor_count"]
    for values in scores.values():
        values["field_accuracy"] = values["exact_fields"] / max(1, values["fields"])
        values["page_accuracy"] = values["exact_pages"] / max(1, values["pages"])
        values["mean_anchor_count"] = values["anchors"] / max(1, values["pages"])
    accepted = (
        scores["full"]["field_accuracy"] >= 0.96
        and scores["full"]["page_accuracy"] >= 0.80
        and scores["partial"]["field_accuracy"] >= 0.85
        and scores["partial"]["mean_anchor_count"] >= 3.0
    )
    result = {"accepted": accepted, "scores": scores, "errors": errors}
    (args.output / "summary.json").write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
    (args.output / "evaluation.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_html(args.output, reports)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if not accepted:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
