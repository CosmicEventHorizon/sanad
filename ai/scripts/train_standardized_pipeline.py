#!/usr/bin/env python3
"""Unattended standardize -> train -> export -> full-pipeline-test -> deploy workflow."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PADDLE_ROOT = ROOT / ".tools/PaddleOCR"
PYTHON = ROOT / ".venv-paddle/bin/python"
ULTRALYTICS_PYTHON = Path("/home/anon/.pyenv/shims/python")


class Workflow:
    def __init__(self, output: Path, epochs: int) -> None:
        self.output = output
        self.epochs = epochs
        self.started = time.time()
        self.state_path = output / "workflow_state.json"
        self.state = {
            "status": "running",
            "stage": "initializing",
            "started_at_epoch": self.started,
            "estimated_total_seconds": 14400,
            "stages": [],
        }
        output.mkdir(parents=True, exist_ok=True)
        self.write_state()

    def write_state(self) -> None:
        self.state["updated_at_epoch"] = time.time()
        self.state["elapsed_seconds"] = time.time() - self.started
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)

    def run(self, stage: str, command: list[str], cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
        self.state["stage"] = stage
        self.write_state()
        stage_started = time.time()
        print(f"\n=== {stage} ===", flush=True)
        subprocess.run(command, cwd=cwd, env=env, check=True)
        self.state["stages"].append({"name": stage, "elapsed_seconds": time.time() - stage_started})
        self.write_state()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "ai/runs/standardized_pipeline")
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset/prepared/standardized_form1")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--reuse-prepared", action="store_true")
    args = parser.parse_args()
    workflow = Workflow(args.output, args.epochs)
    ppocr_data = ROOT / "dataset/prepared/ppocrv6_standardized"
    ppocr_run = args.output / "ppocrv6"
    candidate_assets = args.output / "candidate_assets"
    try:
        if not args.reuse_prepared:
            workflow.run(
                "prepare_standardized_camera_dataset",
                [str(PYTHON), "ai/scripts/prepare_standardized_form1.py", "--output", str(args.dataset), "--overwrite"],
            )
        workflow.run(
            "validate_standardization_and_regenerated_labels",
            [
                str(PYTHON),
                "ai/scripts/validate_standardized_upstream.py",
                "--dataset",
                str(args.dataset),
                "--output",
                str(args.output / "upstream_validation"),
            ],
        )
        workflow.run(
            "train_checkbox_classifier_on_standardized_crops",
            [
                str(ULTRALYTICS_PYTHON),
                "ai/scripts/train_checkbox_linear.py",
                "--dataset",
                str(args.dataset),
                "--output",
                str(args.output / "candidates/checkbox_linear.json"),
            ],
        )
        workflow.run(
            "train_anchor_and_handwriting_detectors",
            [
                str(ULTRALYTICS_PYTHON),
                "ai/scripts/train_standardized_detectors.py",
                "--dataset",
                str(args.dataset),
                "--output",
                str(args.output),
                "--epochs",
                str(args.epochs),
            ],
        )
        if ppocr_data.exists():
            shutil.rmtree(ppocr_data)
        workflow.run(
            "generate_ocr_crops_through_candidate_pipeline",
            [
                str(PYTHON),
                "ai/scripts/prepare_ppocrv6_pipeline_crops.py",
                "--source",
                str(args.dataset / "ocr_source"),
                "--detector",
                str(args.output / "candidates/standardized_handwriting.onnx"),
                "--output",
                str(ppocr_data),
            ],
        )
        paddle_env = dict(os.environ)
        paddle_env["FLAGS_use_legacy_linear"] = "1"
        workflow.run(
            "fine_tune_ppocrv6_on_candidate_crops",
            [
                str(PYTHON),
                "-u",
                "tools/train.py",
                "-c",
                str(ROOT / "ai/config/ppocrv6_shared_handwriting.yml"),
                "-o",
                f"Global.pretrained_model={ROOT / 'ai/runs/ppocrv6_form1_pipeline/best_accuracy'}",
                "Global.checkpoints=",
                f"Global.save_model_dir={ppocr_run}",
                "Global.epoch_num=15",
                "Global.save_epoch_step=15",
                "Global.eval_batch_step=[0,200]",
                "Optimizer.lr.learning_rate=0.00002",
                f"Train.dataset.data_dir={ppocr_data}",
                f"Train.dataset.label_file_list=[{ppocr_data / 'shared_train.txt'}]",
                f"Eval.dataset.data_dir={ppocr_data}",
                f"Eval.dataset.label_file_list=[{ppocr_data / 'shared_val.txt'}]",
            ],
            cwd=PADDLE_ROOT,
            env=paddle_env,
        )
        inference = ppocr_run / "inference"
        workflow.run(
            "export_ppocrv6",
            [
                str(PYTHON),
                "tools/export_model.py",
                "-c",
                str(ROOT / "ai/config/ppocrv6_shared_handwriting.yml"),
                "-o",
                f"Global.pretrained_model={ppocr_run / 'best_accuracy'}",
                f"Global.save_inference_dir={inference}",
            ],
            cwd=PADDLE_ROOT,
            env=paddle_env,
        )
        workflow.run(
            "convert_ppocrv6_to_onnx",
            [
                str(ROOT / ".venv-paddle/bin/paddle2onnx"),
                "--model_dir",
                str(inference),
                "--model_filename",
                "inference.json",
                "--params_filename",
                "inference.pdiparams",
                "--save_file",
                str(inference / "recognizer.onnx"),
                "--opset_version",
                "17",
                "--enable_onnx_checker",
                "True",
            ],
        )
        if candidate_assets.exists():
            shutil.rmtree(candidate_assets)
        shutil.copytree(ROOT / "app/src/main/assets", candidate_assets)
        shutil.copy2(args.output / "candidates/standardized_anchors.onnx", candidate_assets / "forms/pregnancy_monitoring/anchors.onnx")
        shutil.copy2(args.output / "candidates/standardized_handwriting.onnx", candidate_assets / "models/handwriting.onnx")
        shutil.copy2(args.output / "candidates/checkbox_linear.json", candidate_assets / "models/checkbox_linear.json")
        shutil.copy2(inference / "recognizer.onnx", candidate_assets / "models/ppocrv6/recognizer.onnx")
        workflow.run(
            "test_complete_standardized_pipeline",
            [
                str(PYTHON),
                "ai/scripts/test_standardized_pipeline.py",
                "--assets",
                str(candidate_assets),
                "--dataset",
                str(args.dataset),
                "--output",
                str(args.output / "evaluation"),
            ],
        )
        shutil.copy2(candidate_assets / "forms/pregnancy_monitoring/anchors.onnx", ROOT / "app/src/main/assets/forms/pregnancy_monitoring/anchors.onnx")
        shutil.copy2(candidate_assets / "models/handwriting.onnx", ROOT / "app/src/main/assets/models/handwriting.onnx")
        shutil.copy2(candidate_assets / "models/checkbox_linear.json", ROOT / "app/src/main/assets/models/checkbox_linear.json")
        shutil.copy2(candidate_assets / "models/ppocrv6/recognizer.onnx", ROOT / "app/src/main/assets/models/ppocrv6/recognizer.onnx")
        workflow.run("build_final_android_apk", [str(ROOT / "gradlew"), ":app:testDebugUnitTest", ":app:assembleDebug"])
        shutil.copy2(ROOT / "app/build/outputs/apk/debug/app-debug.apk", Path("/home/anon/Sanad-standardized-debug.apk"))
        workflow.state["status"] = "complete"
        workflow.state["stage"] = "complete"
        workflow.state["apk"] = "/home/anon/Sanad-standardized-debug.apk"
        workflow.write_state()
    except BaseException as error:
        workflow.state["status"] = "failed"
        workflow.state["error"] = repr(error)
        workflow.write_state()
        raise


if __name__ == "__main__":
    main()
