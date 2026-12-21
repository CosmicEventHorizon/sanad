# Schema release validation — 1.3.0

The approved `DATABASE_SCHEMA.md` and Drawio Attributes page define the schema. Room version 3, generated SQL/Kotlin and downloaded `models/database_schema.json` agree on all 13 tables and 341 columns, including type affinity and NOT NULL constraints.

| Check | Result |
| --- | --- |
| Source document, diagram, exported Room schema and all eight JSON bundles | Passed |
| App JVM tests, including typed value parsing and every form grammar rule | 38 passed |
| Runtime JVM tests | 22 passed |
| Python OTA tests | 4 passed |
| Android: all eight classifier outputs use canonical form names | Passed |
| Android: every approved column round-trips across all 13 tables | Passed |
| Android: invalid values, foreign keys and transaction rollback | Passed |
| Android: review, edit and save all eight forms through Compose and Room | Passed |
| Android: expanded legacy migration with missing/conflicting CINs | Passed |
| Android: native compact reader + canonical numeric grammar on a pipeline-generated crop | Passed (3485 g → REAL 3485.0) |
| Host: setup gate, downloaded feature/resources/native bridge, background progress and notifications | 4 passed |
| Anonymous download and SHA-256 verification of final feature and new asset objects | Passed |

Android validation uses an Android 14 x86_64 software emulator. The integration fixture replaces the large specialist readers with explicit unusable placeholders; it retains the actual compact readers and detection models. The full-page native smoke run was interrupted after approximately 17 minutes in the first 1280-pixel detector on the software emulator. KVM passed its access check but failed at VM entry; no physical device was connected. Native OCR is checked separately on a saved pipeline crop. This is functional/schema validation, not a comprehensive Latin/Arabic OCR accuracy benchmark or phone latency measurement. Model weights and reader-selection profiles are unchanged.

The release has 88 logical files / 85 unique objects. Fifty existing model/asset objects are reused by content hash; 35 new objects total approximately 14.14 MB. Fresh setup still requires approximately 3.1 GB of logical assets. The ARM64 model-free installer is 56,747,776 bytes and retains the existing signing certificate and host API 1.

Nineteen field positions have no validated capture implementation and remain blank for manual review. Each has an explicit TODO in `UnsupportedCapture.kt`; matching template metadata marks capture unsupported. No patient first/last-name split, birth date or CIN is fabricated from form numbers or combined handwriting.

Legacy migration archives original patients and records privately before altering the schema. Identified, recognized records are imported; invalid individual values and rows with missing/conflicting CINs remain recoverable in the archive. Imported records require review again. A user interface for recovering archived records remains TODO.

Reproduce source/JVM checks with `tools/check_schema.py` and the Gradle tasks in the root README. Build a local fixture with `ota/make_device_fixture.py`, then use `ota/run_schema_validation.py` and `ota/run_device_validation.py` with an explicit device serial. Fixtures are local test artifacts and must never be published as OTA manifests.
