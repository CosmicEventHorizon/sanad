#!/usr/bin/env python3
"""Source-only qualification of equal-weight CTC ensembles with one ONNX input.

This combines independently qualified readers with the same input/dictionary.
No expected field answers, range rules or camera evaluation photos are used.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import shutil

import cv2
import numpy as np

from benchmark_mobile_ocr import PaddleRecognizer, distance
from robust_crop_processing import augment_crop, recolor_handwriting

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "ai/runs/production-completion"


def export_ensemble(left, right, destination):
    import onnx
    from onnx import compose, helper, numpy_helper

    a = compose.add_prefix(onnx.load(left), "left/")
    b = compose.add_prefix(onnx.load(right), "right/")
    assert len(a.graph.input) == len(b.graph.input) == 1
    assert len(a.graph.output) == len(b.graph.output) == 1
    model = compose.merge_models(a, b, [])
    source = a.graph.input[0].name
    redundant = b.graph.input[0].name
    for node in model.graph.node:
        for index, name in enumerate(node.input):
            if name == redundant:
                node.input[index] = source
    inputs = [x for x in model.graph.input if x.name != redundant]
    del model.graph.input[:]
    model.graph.input.extend(inputs)
    first, second = (x.name for x in model.graph.output)
    output = onnx.ValueInfoProto()
    output.CopyFrom(model.graph.output[0])
    output.name = "probabilities"
    del model.graph.output[:]
    model.graph.output.append(output)
    model.graph.initializer.append(numpy_helper.from_array(np.array(.5, np.float32), "ensemble/half"))
    model.graph.node.extend([
        helper.make_node("Add", [first, second], ["ensemble/sum"], name="ensemble/add"),
        helper.make_node("Mul", ["ensemble/sum", "ensemble/half"], [output.name], name="ensemble/mean"),
    ])
    onnx.checker.check_model(model)
    onnx.save(model, destination)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--left", type=Path, required=True)
    parser.add_argument("--right", type=Path, required=True)
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--horizontal-scale", type=float, default=1.)
    args = parser.parse_args()
    assert os.environ.get("SANAD_ARCH_ONLY") == "1"
    assert args.name.replace("_", "").isalnum()
    assert .5 <= args.horizontal_scale <= 2.5
    for source in [args.left, args.right, args.evaluation]:
        assert source.resolve().is_relative_to(ROOT)
    output = RUN / "ocr_training" / args.name
    output.mkdir(exist_ok=False)
    cv2.setNumThreads(1)
    readers = [PaddleRecognizer(p / "recognizer.onnx", p / "ppocrv6_dict.txt", threads=2)
               for p in [args.left, args.right]]
    assert readers[0].characters == readers[1].characters
    assert all(getattr(readers[0], key) == getattr(readers[1], key) for key in
               ["height", "base_width", "resize_mode", "preprocessing", "dynamic_width", "padding_value"])
    rows = json.loads(args.evaluation.read_text())
    counts = defaultdict(lambda: dict(samples=0, exact=0, edits=0, characters=0))
    examples = []
    predictions = []
    for index, row in enumerate(rows):
        pixels = cv2.imread(row["path"])
        assert pixels is not None
        seed = int(hashlib.sha256(row["path"].encode()).hexdigest()[:8], 16)
        for condition in ["raw", "camera", "ink_camera"]:
            rng = np.random.default_rng(seed)
            image = pixels if condition == "raw" else augment_crop(
                recolor_handwriting(pixels, rng) if condition == "ink_camera" else pixels, rng, .8)
            if args.horizontal_scale != 1:
                image = cv2.resize(image, (round(image.shape[1]*args.horizontal_scale), image.shape[0]),
                                   interpolation=cv2.INTER_CUBIC)
            first, second = [reader.probabilities(image) for reader in readers]
            assert first.shape == second.shape
            mean = (first+second)*.5
            if len(examples) < 12:
                examples.append((image.copy(), mean.copy()))
            outputs = dict(primary=readers[0].decode(first), other=readers[1].decode(second),
                           ensemble=readers[0].decode(mean))
            for name, text in outputs.items():
                for cohort in ["overall", row["kind"], condition, row["kind"]+"/"+condition]:
                    bucket = counts[name+"/"+cohort]
                    bucket["samples"] += 1
                    bucket["exact"] += text == row["text"]
                    bucket["edits"] += distance(row["text"], text)
                    bucket["characters"] += len(row["text"])
            predictions.append(dict(path=row["path"], expected=row["text"], condition=condition,
                                    kind=row["kind"], outputs=outputs))
        if index % 32 == 0:
            print(index, len(rows), flush=True)
    metrics = {key: dict(**value, cer=value["edits"]/max(1, value["characters"]))
               for key, value in counts.items()}
    passed = metrics["ensemble/overall"]["cer"] < metrics["primary/overall"]["cer"]-.001
    for cohort, tolerance in [("camera", .002), ("ink_camera", .002), ("organizer", .01),
                              ("real", .01), ("real_french", .01), ("genuine_digit_composite", .01)]:
        if "ensemble/"+cohort in metrics:
            passed = passed and metrics["ensemble/"+cohort]["cer"] <= metrics["primary/"+cohort]["cer"]+tolerance
    report = dict(passed=passed, metrics=metrics, drive_testdata_used=False,
                  weighting="Equal posterior probabilities; no learned calibration weights",
                  sources={str(p): hashlib.sha256((p/"recognizer.onnx").read_bytes()).hexdigest()
                           for p in [args.left, args.right]})
    (output/"predictions.json").write_text(json.dumps(predictions, ensure_ascii=False))
    if passed:
        inference = output/"inference"
        inference.mkdir()
        export_ensemble(args.left/"recognizer.onnx", args.right/"recognizer.onnx", inference/"recognizer.onnx")
        for name in ["ppocrv6_dict.txt", "input_configuration.json"]:
            shutil.copy2(args.left/name, inference/name)
        combined = PaddleRecognizer(inference/"recognizer.onnx", inference/"ppocrv6_dict.txt", threads=2)
        maximum = max(float(np.max(np.abs(combined.probabilities(image)-expected)))
                      for image, expected in examples)
        report["export_maximum_probability_error"] = maximum
        report["passed"] = maximum < 1e-5
    (output/"qualification.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(dict(passed=report["passed"], primary=metrics["primary/overall"]["cer"],
                          ensemble=metrics["ensemble/overall"]["cer"])), flush=True)


if __name__ == "__main__":
    main()
