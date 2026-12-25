#!/usr/bin/env python3
"""Prepare an immutable OTA release without copying multi-GB model packs.

No network writes. Upload files in uploads/ first; use finalize only after Drive
has assigned their IDs. latest.json is the final publication operation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FOLDER_ID = "1Y-L3LHy8uOTL13ETE94dcEdym1A3BFpv"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while data := stream.read(1024 * 1024):
            digest.update(data)
    return digest.hexdigest()



def assign_drive_folders(plan, release):
    """Physical Drive organization; app asset paths and immutable file IDs stay independent."""
    groups = {}
    for item in plan:
        path = item["path"]
        parts = path.split("/")
        name = parts[-1]
        if path == "feature.apk":
            folder = f"releases/{release}/features"
        elif parts[0] == "forms":
            kind = "detectors" if name.endswith(".onnx") else "templates" if name.endswith((".jpg", ".png", ".webp")) else "configuration"
            folder = f"models/{parts[1]}/{kind}"
        elif name.endswith("_dict.txt"):
            folder = "models/shared/ocr/dictionaries"
        elif name in {"form_title_detector.onnx", "form_title_detector.json"}:
            folder = "models/shared/detectors"
        elif name in {"forms.onnx", "forms.json", "form_routing.json", "script.onnx", "script.json", "document_orientation.onnx"}:
            folder = "models/shared/classifiers"
        elif name in {"handwriting.onnx", "handwriting.json", "checkbox_linear.json"}:
            folder = "models/shared/detectors"
        elif parts[1] == "dayone" and len(parts) > 3:
            folder = f"models/shared/ocr/{parts[2]}"
        elif len(parts) > 2 and parts[1] != "dayone":
            folder = f"models/shared/ocr/{parts[1]}"
        else:
            folder = "models/shared/detectors" if name.endswith(".onnx") else "models/shared/configuration"
        item["drive_folder"] = folder
        groups.setdefault(item["upload_name"], []).append(item)
    # Identical assets referenced by multiple forms remain one immutable upload.
    for items in groups.values():
        destinations = {item["drive_folder"] for item in items}
        if len(destinations) > 1:
            kinds = {folder.rsplit("/", 1)[-1] for folder in destinations}
            if all(folder.startswith("models/shared/ocr/") for folder in destinations):
                folder = "models/shared/ocr/common"
            elif len(kinds) == 1:
                folder = "models/shared/" + next(iter(kinds))
            else:
                raise ValueError("Shared upload has conflicting roles")
            for item in items:
                item["drive_folder"] = folder
    layout_file = ROOT / "ota/drive-layout.json"
    folders = json.loads(layout_file.read_text()).get("folders", {}) if layout_file.exists() else {}
    for item in plan:
        item["drive_folder_id"] = folders.get(item["drive_folder"])
    return plan


def asset_sources(root=ROOT):
    assets = root / "app/src/main/assets"
    sources = {}
    for category in ("forms", "models"):
        for path in sorted((assets / category).rglob("*")):
            if path.is_file() and path.suffix.lower() in {".json", ".txt", ".onnx", ".png", ".jpg", ".jpeg"}:
                sources[path.relative_to(assets).as_posix()] = path
    manifest = json.loads((assets / "models/dayone/weights_manifest.json").read_text())
    for relative, item in manifest["files"].items():
        path = root / "ai/model_packs/dayone" / relative
        if not path.is_file() or path.stat().st_size != item["bytes"]:
            raise ValueError("Missing original model: " + relative)
        sources["models/dayone/" + relative] = path
    return sources


def strip_feature(source, target):
    """Host provides native engines. Feature owns its DEX and resource table."""
    temporary = target.with_suffix(".building.apk")
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for item in original.infolist():
            upper = item.filename.upper()
            signature = upper == "META-INF/MANIFEST.MF" or (upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")))
            if item.filename.startswith(("lib/", "assets/")) or signature:
                continue
            with original.open(item) as inp, out.open(item.filename, "w") as dst:
                shutil.copyfileobj(inp, dst, 1024 * 1024)
    temporary.replace(target)


def assert_model_free(apk):
    with zipfile.ZipFile(apk) as archive:
        forbidden = [name for name in archive.namelist() if name.startswith(("assets/models/", "assets/forms/")) or name.endswith((".onnx", ".tflite", ".pt", ".safetensors"))]
        if forbidden:
            raise ValueError("APK still bundles pipeline files: " + str(forbidden[:5]))
        if "classes.dex" not in archive.namelist():
            raise ValueError("APK is missing executable code")


def verify_resource_ids(root=ROOT):
    def symbols(module):
        path = root / module / "build/intermediates/runtime_symbol_list/release/processReleaseResources/R.txt"
        result = {}
        for line in path.read_text().splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[0] == "int":
                result[tuple(parts[1:3])] = parts[3]
        return result
    host, feature = symbols("launcher"), symbols("app")
    mismatches = [key for key in host.keys() & feature.keys() if host[key] != feature[key]]
    if mismatches:
        raise ValueError("Host/feature resource IDs differ: " + repr(mismatches[:5]))
    return len(host.keys() & feature.keys())


def stage_immutable(source, link, digest):
    if not link.exists():
        if source.suffix == ".onnx":
            os.link(source, link)
        else:
            shutil.copy2(source, link)
    elif sha256(link) != digest:
        raise ValueError("An immutable upload file was changed: " + link.name)
    elif source.suffix != ".onnx" and os.path.samefile(source, link):
        link.unlink()
        shutil.copy2(source, link)


def prepare(args):
    if shutil.disk_usage(ROOT).free < 12 * 1024**3:
        raise RuntimeError("Preserve at least 12 GiB free on Arch")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.release) or args.sequence < 1:
        raise ValueError("Invalid release/version")
    out = args.out.resolve()
    if not out.is_relative_to(ROOT / "ota/dist"):
        raise ValueError("Release artifacts must stay under ota/dist on Arch")
    out.mkdir(parents=True, exist_ok=True)
    uploads = out / "uploads"
    uploads.mkdir(exist_ok=True)
    assert_model_free(args.apk)
    assert_model_free(args.feature)
    shared_resources = verify_resource_ids()
    feature = out / "feature.apk"
    strip_feature(args.feature, feature)
    sources = {"feature.apk": feature, **asset_sources()}
    weights_expected = json.loads((ROOT / "app/src/main/assets/models/dayone/weights_manifest.json").read_text())["files"]
    files, plan = [], []
    for name, source in sources.items():
        if source.stat().st_dev != ROOT.stat().st_dev:
            raise ValueError("All release sources must be on Arch")
        digest = sha256(source)
        expected = weights_expected.get(name.removeprefix("models/dayone/")) if name.startswith("models/dayone/") else None
        if expected and digest != expected["sha256"]:
            raise ValueError("Original model checksum differs: " + name)
        upload_name = digest + "_" + source.name
        link = uploads / upload_name
        stage_immutable(source, link, digest)
        files.append(dict(path=name, sha256=digest, bytes=source.stat().st_size, drive_id=None))
        plan.append(dict(path=name, upload_name=upload_name, local_file=str(link), sha256=digest, bytes=source.stat().st_size))
    assign_drive_folders(plan, args.release)
    keep = {item["upload_name"] for item in plan}
    for old in uploads.iterdir():
        if old.name not in keep:
            old.unlink()
    template = dict(schema=1, release=args.release, sequence=args.sequence, min_host_api=1, max_host_api=1, files=files)
    (out / "latest.template.json").write_text(json.dumps(template, indent=2) + "\n")
    (out / "upload-plan.json").write_text(json.dumps(dict(folder_id=FOLDER_ID, files=plan), indent=2) + "\n")
    release_apk = out / ("Sanad-" + args.release + "-OTA.apk")
    shutil.copy2(args.apk, release_apk)
    summary = dict(release=args.release, files=len(files), download_bytes=sum(item["bytes"] for item in files),
        apk=str(release_apk), apk_bytes=release_apk.stat().st_size, apk_sha256=sha256(release_apk),
        shared_resource_ids=shared_resources, models_bundled=False, drive_published=False)
    (out / "release-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


def finalize(args):
    out = args.out.resolve()
    template = json.loads((out / "latest.template.json").read_text())
    plan = json.loads((out / "upload-plan.json").read_text())
    ids = json.loads(args.drive_map.read_text())
    by_path = {item["path"]: item for item in plan["files"]}
    for staged in plan["files"]:
        if sha256(Path(staged["local_file"])) != staged["sha256"]:
            raise ValueError("A staged file changed after preparation: " + staged["path"])
    for item in template["files"]:
        file_id = ids.get(by_path[item["path"]]["upload_name"])
        if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", file_id):
            raise ValueError("Missing uploaded Drive ID: " + item["path"])
        item["drive_id"] = file_id
    (out / "latest.json").write_text(json.dumps(template, indent=2) + "\n")
    print("Ready to publish LAST:", out / "latest.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("--release", required=True)
    p.add_argument("--sequence", type=int, required=True)
    p.add_argument("--apk", type=Path, default=ROOT / "launcher/build/outputs/apk/release/launcher-release.apk")
    p.add_argument("--feature", type=Path, default=ROOT / "app/build/outputs/apk/release/app-release-unsigned.apk")
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(run=prepare)
    p = commands.add_parser("finalize")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--drive-map", type=Path, required=True, help="JSON mapping uploaded filenames to real Drive file IDs")
    p.set_defaults(run=finalize)
    args = parser.parse_args()
    args.run(args)

if __name__ == "__main__":
    main()
