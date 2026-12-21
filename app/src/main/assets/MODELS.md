# Model assets and canonical forms

The frozen DayOne pack supplies eight YOLO label detectors, shared handwriting detection, form/script classification and specialist Latin, Arabic, numerical and date readers. Compact PP-OCR readers are selected for the configured faster form profiles; `FormOcrConfig.kt` remains the source for per-form reader selection. This schema release preserves all existing model weights, reader profiles and classifier channel indices.

The canonical form names are RecordDetails, MotherHistory, Pregnancy, Delivery, MotherEarlyPP, NeonateEarlyPN, MotherLatePP and NeonateLatePN. `database_schema.json` mirrors the approved relational schema. Each `forms/<name>` bundle supplies the ordered template, grammar, detector-to-field bindings and pipeline specification. Independent Boolean options reuse their original validated crop geometry. Missing capture support is explicit in template metadata and `UnsupportedCapture.kt`; unsupported values remain blank for manual entry.

The public installer contains no model/form assets. The OTA feature and immutable asset objects are published separately to Drive, size/hash-checked and activated together. Model files are loaded through the shared OTA resolver. Readers run sequentially to limit memory use. Development test fixtures may omit the large specialist readers and must never be published.

Text routing uses script classification; numerical and date fields retain their configured specialized or compact routes. Grammar parsing uses observed output, without expected-value correction. Confidence is uncalibrated and output requires human review. No new OCR accuracy or phone latency claim is made for this schema release.

Provenance includes `microsoft/trocr-base-handwritten` (MIT), the source project's date/numeric fine-tunes, `MohamedRashad/arabic-small-nougat` (GPL-3.0), and the PP-OCR compact readers with their accompanying notices. Preserve upstream notices on redistribution. Model binaries are excluded from Git and staged using immutable hardlinks on Arch. `ai/scripts/port_dayone_models.py` stages frozen weights without replacing schema-owned form metadata.
