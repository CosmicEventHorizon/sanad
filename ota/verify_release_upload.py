#!/usr/bin/env python3
"""Reassemble an already signed APK delivered on a temporary Git upload branch.

No models or signing keys are sent to CI. Only the public installer is uploaded.
The temporary branch is removed after its release asset has been verified.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import zipfile


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while data := stream.read(1024 * 1024):
            sha.update(data)
    return sha.hexdigest()


def assemble(root=Path("_release-upload")):
    manifest = json.loads((root / "release.json").read_text())
    version = manifest["version"]
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?", version)
    assert re.fullmatch(r"[0-9a-f]{40}", manifest["source_sha"])
    assert 0 < manifest["bytes"] < 512 * 1024 * 1024
    assert re.fullmatch(r"[0-9a-f]{64}", manifest["sha256"])
    parts = manifest["parts"]
    assert 1 <= len(parts) <= 8
    assert len({p["name"] for p in parts}) == len(parts)
    output = root / ("Sanad-" + version + "-OTA.apk")
    with output.open("wb") as destination:
        for part in parts:
            assert re.fullmatch(r"part-[0-9]{3}", part["name"])
            source = root / part["name"]
            assert source.stat().st_size == part["bytes"] and digest(source) == part["sha256"]
            with source.open("rb") as stream:
                while data := stream.read(1024 * 1024):
                    destination.write(data)
    assert output.stat().st_size == manifest["bytes"] and digest(output) == manifest["sha256"]
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        assert "classes.dex" in names and "AndroidManifest.xml" in names
        assert not any(name.startswith(("assets/models/", "assets/forms/")) or name.endswith((".onnx", ".tflite", ".safetensors", ".pt")) for name in names)
    print("Verified signed model-free installer:", output.name, manifest["bytes"], manifest["sha256"])
    values = dict(RELEASE_TAG="v" + version, RELEASE_VERSION=version, APK_PATH=str(output), SOURCE_SHA=manifest["source_sha"])
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a") as env:
            for key, value in values.items():
                env.write(key + "=" + value + "\n")
    return output


if __name__ == "__main__":
    assemble()
