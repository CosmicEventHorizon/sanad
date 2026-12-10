# Local model assets

The active pipeline imports the original DayOne project's frozen eight-form mobile pack using `ai/scripts/port_dayone_models.py`. It uses eight YOLO11n-OBB label detectors, shared handwriting YOLO, MobileNet form/script classifiers, TrOCR Latin/date/numeric readers, and the Arabic small Nougat reader. The former PP-OCR files are retained locally as prior experiments and are not selected by the active form specifications.

All detectors, reader metadata and OCR encoder/decoder weights are bundled in the APK. `assembleDebug` and `assembleRelease` finalize the APK using `ai/scripts/bundle_ocr_apk.py`, which streams weights into aligned ZIP32 entries and verifies their SHA-256 hashes. Debug APKs are signed and verified; release APKs retain their normal unsigned status for release signing. No separate model download or import is required. One encoder/decoder pair is loaded at a time.

Handwriting routing automatically uses the crop script classifier and tries both text readers when uncertain. Dates and numbers always use their specialist readers. Numeric units, explicit pressure pairs, written booleans, and dates are parsed from observed OCR text; no expected-value corrections are applied. OCR confidence is uncalibrated and ambiguous routes require review.

Upstream provenance: `microsoft/trocr-base-handwritten` (MIT), source project's date/numeric fine-tunes of TrOCR, and `MohamedRashad/arabic-small-nougat` (GPL-3.0). Preserve these model notices in redistribution. The source repository and exact pack manifest hash are recorded in the generated `ai/model_packs/dayone_port.json`. The Arabic reader currently fails the Arabic handwriting quality gate; integration does not establish recognition quality.

Form bundles retain the newer application's catalog, processing-service, review and persistence architecture. All eight forms' extracted fields are displayed and saved. Model binaries are excluded from Git and are hardlinked locally on Arch during staging to avoid duplicate storage.
