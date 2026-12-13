#!/usr/bin/env python3
"""Install the model-free host and exercise a downloaded feature on Android.

Uses only the specified adb serial. The fixture is local test data, not a public
OTA publication. This tests module startup/UI, not OCR accuracy or phone speed.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "ai/runs/ota/device")
    parser.add_argument("--skip-host-install", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    adb = ["rtk", "proxy", "adb", "-s", args.serial]
    def call(command, timeout=600):
        result = subprocess.run(adb + command, capture_output=True, text=True, timeout=timeout)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout
    if not args.skip_host_install:
        print("Installing model-free host…", flush=True)
        call(["install", "--no-streaming", "-r", "-t", str(ROOT / "launcher/build/outputs/apk/debug/launcher-debug.apk")])
    print("Installing integration tests…", flush=True)
    call(["install", "--no-streaming", "-r", "-t", str(ROOT / "launcher/build/outputs/apk/androidTest/debug/launcher-debug-androidTest.apk")])
    print("Copying local module test fixture…", flush=True)
    call(["push", str(args.fixture), "/data/local/tmp/sanad-startup-fixture.zip"])
    print("Testing setup gate and downloaded code/resources/native bridge/UI…", flush=True)
    started = time.time()
    with (args.output / "instrumentation.log").open("w") as log:
        result = subprocess.run(adb + ["shell", "am", "instrument", "-w", "-r", "-e", "class", "com.sanad.host.OtaFeatureInstrumentedTest,com.sanad.host.BackgroundDownloadInstrumentedTest",
            "-e", "fixture_zip", "/data/local/tmp/sanad-startup-fixture.zip", "com.sanad.app.test/androidx.test.runner.AndroidJUnitRunner"],
            stdout=log, stderr=subprocess.STDOUT, timeout=900)
    text = (args.output / "instrumentation.log").read_text()
    passed = result.returncode == 0 and bool(re.search(r"OK\s*\(4 tests\)", text)) and "FAILURES!!!" not in text
    summary = dict(passed=passed, tests=4, device_serial=args.serial,
        elapsed_seconds=round(time.time() - started, 2), public_drive_download_tested=False,
        downloaded_feature_installed=False, ocr_accuracy_benchmark=False,
        device_model=call(["shell", "getprop", "ro.product.model"]).strip(),
        emulator=call(["shell", "getprop", "ro.kernel.qemu"]).strip() == "1")
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2), flush=True)
    if not passed:
        print(text[-8000:])
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
