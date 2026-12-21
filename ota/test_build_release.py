import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
import zipfile

spec = importlib.util.spec_from_file_location("build_release", Path(__file__).with_name("build_release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseToolsTest(unittest.TestCase):
    def test_apk_model_check_rejects_bundled_models(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / "bad.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("classes.dex", "dex")
                archive.writestr("assets/models/reader.onnx", "weights")
            with self.assertRaisesRegex(ValueError, "bundles pipeline"):
                release.assert_model_free(apk)

    def test_feature_keeps_code_resources_and_removes_native_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "source.apk", Path(directory) / "feature.apk"
            with zipfile.ZipFile(source, "w") as archive:
                for name in ["classes.dex", "resources.arsc", "AndroidManifest.xml", "lib/arm64-v8a/engine.so", "META-INF/CERT.RSA"]:
                    archive.writestr(name, name)
            release.strip_feature(source, target)
            staged = Path(directory) / "immutable-upload.apk"
            staged.hardlink_to(target)
            old = release.sha256(staged)
            with zipfile.ZipFile(source, "a") as archive:
                archive.writestr("classes2.dex", "new code")
            release.strip_feature(source, target)
            self.assertEqual(old, release.sha256(staged))
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(set(archive.namelist()), {"classes.dex", "classes2.dex", "resources.arsc", "AndroidManifest.xml"})

    def test_finalization_requires_real_ids_and_unchanged_staged_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "model.onnx"
            data.write_text("model")
            template = {"files": [{"path": "models/test.onnx", "drive_id": None}]}
            plan = {"files": [{"path": "models/test.onnx", "upload_name": "hash_model.onnx", "local_file": str(data), "sha256": release.sha256(data)}]}
            (root / "latest.template.json").write_text(json.dumps(template))
            (root / "upload-plan.json").write_text(json.dumps(plan))
            mapping = root / "ids.json"
            mapping.write_text("{}")
            args = SimpleNamespace(out=root, drive_map=mapping)
            with self.assertRaisesRegex(ValueError, "Missing uploaded"):
                release.finalize(args)
            self.assertFalse((root / "latest.json").exists())
            mapping.write_text(json.dumps({"hash_model.onnx": "real_public_file_id"}))
            release.finalize(args)
            self.assertEqual("real_public_file_id", json.loads((root / "latest.json").read_text())["files"][0]["drive_id"])
            data.write_text("changed")
            with self.assertRaisesRegex(ValueError, "staged file changed"):
                release.finalize(args)

    def test_upload_layout_keeps_models_grouped_and_deduplicates_shared_form_configuration(self):
        plan = [
            dict(path="forms/Delivery/dayone_anchors.onnx", upload_name="detector"),
            dict(path="forms/NeonateEarlyPN/grammar.json", upload_name="same-grammar"),
            dict(path="forms/NeonateLatePN/grammar.json", upload_name="same-grammar"),
            dict(path="models/ppocrv5_arabic/ppocrv6_dict.txt", upload_name="dictionary"),
            dict(path="feature.apk", upload_name="feature"),
        ]
        release.assign_drive_folders(plan, "1.4.0")
        self.assertEqual("models/Delivery/detectors", plan[0]["drive_folder"])
        self.assertEqual("models/shared/configuration", plan[1]["drive_folder"])
        self.assertEqual(plan[1]["drive_folder"], plan[2]["drive_folder"])
        self.assertEqual("models/shared/ocr/dictionaries", plan[3]["drive_folder"])
        self.assertEqual("releases/1.4.0/features", plan[4]["drive_folder"])
        self.assertEqual("forms/Delivery/dayone_anchors.onnx", plan[0]["path"])
        shared_readers = [dict(path=f"models/dayone/{language}/reader.json", upload_name="shared-reader") for language in ("latin", "numeric")]
        release.assign_drive_folders(shared_readers, "1.4.0")
        self.assertEqual({"models/shared/ocr/common"}, {item["drive_folder"] for item in shared_readers})

    def test_metadata_snapshot_survives_source_regeneration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, staged = root / "schema.json", root / "immutable.json"
            source.write_text("version 3")
            staged.hardlink_to(source)
            release.stage_immutable(source, staged, release.sha256(source))
            source.write_text("version 4")
            self.assertEqual("version 3", staged.read_text())
            new = root / "new-immutable.json"
            release.stage_immutable(source, new, release.sha256(source))
            source.write_text("version 5")
            self.assertEqual("version 4", new.read_text())

    def test_all_shared_resource_ids_must_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module, value in [("launcher", "0x7f010001"), ("app", "0x7f010002")]:
                path = root / module / "build/intermediates/runtime_symbol_list/release/processReleaseResources/R.txt"
                path.parent.mkdir(parents=True)
                path.write_text("int string shared " + value + "\n")
            with self.assertRaisesRegex(ValueError, "resource IDs differ"):
                release.verify_resource_ids(root)

if __name__ == "__main__":
    unittest.main()
