#!/usr/bin/env python3
"""Build local Android test data. Never upload this fixture as an OTA release.

Default tests DEX/resources/native bridge/UI, excluding the 2.8 GB specialist
readers. --full includes every model for the existing full-pipeline tests.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def build(dist, output, full=False):
    manifest = json.loads((dist / "latest.template.json").read_text())
    plan = json.loads((dist / "upload-plan.json").read_text())
    by_path = {entry["path"]: entry for entry in plan["files"]}
    substitutions = {}
    if not full:
        placeholder = b"Startup integration fixture: specialist reader deliberately unavailable."
        for entry in manifest["files"]:
            if entry["path"].startswith("models/dayone/") and ("/encoder" in entry["path"] or "/decoder" in entry["path"]):
                entry["sha256"] = hashlib.sha256(placeholder).hexdigest()
                entry["bytes"] = len(placeholder)
                substitutions[entry["path"]] = placeholder
    manifest["release"] = "device-validation-only"
    for entry in manifest["files"]:
        entry["drive_id"] = "local_test_fixture_only"
    output.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as archive:
        archive.writestr("fixture-manifest.json", json.dumps(manifest))
        for entry in manifest["files"]:
            name = entry["sha256"] + (".apk" if entry["path"] == "feature.apk" else ".bin")
            if name not in seen:
                if entry["path"] in substitutions:
                    archive.writestr(name, substitutions[entry["path"]])
                else:
                    archive.write(by_path[entry["path"]]["local_file"], name)
                seen.add(name)
    print(output, output.stat().st_size, "bytes", len(manifest["files"]), "files", "full pipeline" if full else "module startup only")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    build(args.dist, args.output, args.full)
