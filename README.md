# Sanad

Sanad captures or imports eight maternal and neonatal forms, runs local ONNX detection/OCR, supports human review, and saves typed patient records in Room. Latin/Arabic handwriting routing and numerical/date readers are selected within the existing pipeline.

## Architecture

`launcher` is the ARM64 installation APK: Android components, shared libraries, native inference engines, OTA setup gate and background download notifications. `app` builds the downloaded feature with Compose UI, domain/application services, Room and form processing. `runtime` provides their versioned interface. Models and form bundles are downloaded from the public Drive channel; the installer contains no models.

Feature packages retain the existing Clean Architecture directories: `presentation`, `application`, `domain`, `infrastructure` and `di`. See [OTA operation and publication](ota/README.md).

## Database and forms

[DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) and [DATABASE_SCHEMA.drawio](DATABASE_SCHEMA.drawio) are the approved source of truth. Room version 3 has 13 relational tables and 341 columns. There are no stored form JSON blobs. Forms are named `RecordDetails`, `MotherHistory`, `Pregnancy`, `Delivery`, `MotherEarlyPP`, `NeonateEarlyPN`, `MotherLatePP` and `NeonateLatePN`. These names also identify bundles, classifier outputs and form JSON metadata.

A Patient has a mandatory CIN and optional first name, last name and birth date. Each Record belongs to a Patient and exactly one concrete form. Pregnancy visits and mother history entries use child tables. Missing observations remain NULL; independent checkboxes remain independent Boolean fields. Printed form numbers are never used as patient identifiers.

Migration from versions 1/2 saves all original rows to app-private `files/migration-archives` before conversion. Recognized records with a real CIN are imported. Invalid values and records with missing or conflicting CINs remain recoverable in that archive; a human-assisted recovery interface is still TODO. A failed archive write aborts migration. No destructive fallback is enabled.

Nineteen field positions have no validated capture support yet. They remain available for manual review, stay blank during extraction, and have explicit comments in [UnsupportedCapture.kt](app/src/main/java/com/sanad/app/domain/schema/UnsupportedCapture.kt). Existing weights and detector channel order are preserved. This schema release does not claim improved OCR accuracy or new phone latency results.

## Build and validation

Use JDK 21, Android SDK 35 / Build Tools 35.0.0, and Android API 26+. Configure `local.properties` with the local SDK path. Large weights, datasets, model packs, runs and APKs are intentionally excluded from Git.

```sh
rtk proxy python tools/check_schema.py
rtk proxy python ai/scripts/run_on_arch.py env ANDROID_HOME=/home/anon/.android_sdk ./gradlew :app:testDebugUnitTest :runtime:testDebugUnitTest :launcher:assembleRelease :app:assembleRelease
```

Install the release `launcher/build/outputs/apk/release/launcher-release.apk`. Development app APKs are for testing and are not the public installer. Debug emulator builds can use `-PsanadTestAbi=x86_64`.

`tools/generate_schema.py` generates Room entities/DAOs, enums, converters, SQL and model schema metadata from the approved Markdown, checking agreement with Drawio. `tools/check_schema.py` checks generated Room columns, all eight templates/grammars, detector channel indices, capture TODOs and SQLite constraints. `schema/capture_map.json` records the approved field-to-crop mapping. `tools/sync_form_assets.py` is a one-time metadata migration utility requiring the original local snapshots; normal builds use the checked-in canonical bundles.

`ai/scripts/port_dayone_models.py --source /path/to/DayOne-Challenge-PolyAIHackathon` stages the original frozen weights without overwriting canonical metadata. Historical training/evaluation scripts and reports under `ai/` describe earlier experiments; they are not benchmarks of this schema release.

Android validation covers every table/column, constraints, migration, all-eight-form classification, review/save and native OCR of a pipeline-generated crop. Host tests cover downloaded code/resources/native loading and background OTA controls. The default integration fixture excludes specialist reader weights and is not a full OCR accuracy benchmark. See [the schema release validation report](schema/VALIDATION.md).
