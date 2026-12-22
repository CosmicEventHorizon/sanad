# Saved scan viewer — Drive feature 1.8.1

| Check | Result |
|---|---|
| Reproduce image-tap failure through the installed 1.5 host with feature 1.8.0 | Confirmed: photo Dialog loses feature resources; Close string raises Resources.NotFoundException |
| App unit tests | Passed: 52; three opt-in backend tests skipped (backend unchanged) |
| Saved-record thumbnail opens full-screen; pinch in/out, pan, double-tap, reset, Close/Back | Passed; Back invokes the activity dispatcher |
| Missing image remains closable; original image storage and schema migrations | Passed: two viewer and three storage/migration cases |
| New photo viewer works through existing host with downloaded code/resources | Passed: two host checks, including pinch zoom after thumbnail tap |
| Anonymous Drive manifest and feature download | Passed: 1.8.1, sequence 8, 89 logical files; root manifest and feature hash verified |

The viewer remains in the existing activity window, retaining the feature resource context. Images decode off the main thread with a 3072-pixel maximum side. Original scan files, model weights, OCR and Room schema are unchanged. Android checks use a software Android 14 x86_64 emulator; no physical phone is connected.

---

# Patient homepage and saved profiles — Drive feature 1.8.0

| Check | Result |
|---|---|
| Schema gate | Passed: 13 tables, 342 columns, eight bundles, 19 capture TODOs |
| App unit and opt-in live Supabase tests | Passed: 55 tests, zero skipped or failed |
| Live patient-only sync before the first form | Passed; synthetic remote row removed afterward |
| Exact patient ownership with duplicate legacy CINs; nameless saved profiles | Passed |
| Android: homepage, saved-patient list, full form history and patient switching | Passed |
| Android: nested Collapse all, retained edits and all-eight-form review/save | Passed |
| Android: persisted sync timestamp, failure/idle retries and patient-only updates | Passed |
| Existing 1.5 host loads the 1.8 feature without installing it | Passed: code, new resources, native bridge and patient-entry homepage |
| Anonymous Drive object verification and active channel | Passed: 1.8.0 / sequence 7 / 89 logical files; exact root manifest and feature hash |

This is a Drive-only API-1 UI/workflow update, sequence 7, using the existing 1.5 host. Room schema, model files, preprocessing and OCR quality are unchanged. Android tests use a software Android 14 x86_64 emulator and synthetic data; they do not establish phone OCR latency or accuracy.

---

# Patient sessions and French titles — Drive feature 1.7.0

| Check | Result |
| --- | --- |
| App JVM suite | 50 passed; 2 opt-in live Supabase tests skipped |
| Session identity/name requirements and private state restoration | Passed |
| No pipeline call without patient; late old-patient and old-capture results discarded | Passed |
| All eight French display titles match headings extracted from local original PDFs | Passed |
| Schema/Room gate | Passed: 13 tables, 342 columns |
| Android navigation: select patient A, save two forms, finish, clear entry, select patient B, save a form | Passed |
| Android: readonly patient identity, OCR-CIN mismatch warning, correct patient foreign keys | Passed |
| Android: existing eight-form review/save regression | Passed |
| Existing 1.5 host loads new code/resources and native bridge | Passed, including new session strings |
| Anonymous object hash and live Drive channel | Passed: 1.7.0 / sequence 6 / 89 logical files |

The session is private workflow state, not a new database table. Saved forms keep the approved Room/Supabase schema. Titles are presentation labels only; form identifiers and model metadata stay canonical. This is a Drive-only API-1 feature update, sequence 6, reusing the 1.5 host. Android validation uses a software Android 14 x86_64 emulator and synthetic data; OCR quality/model weights and preprocessing are unchanged.

## Previous release evidence — 1.6.0

| Check | Result |
| --- | --- |
| App JVM suite | 45 passed; 2 opt-in live Supabase tests skipped |
| Editable field coverage, all eight forms: no missing/duplicate keys | Passed |
| Nine independent Pregnancy visits, clinical groups no larger than seven fields | Passed |
| Labels remove technical row prefixes while preserving supplied human labels | Passed |
| Room/schema gate | Passed: 13 tables, 342 columns |
| Android: edits survive visit switching; missing CIN reopens patient; correct child values saved | Passed |
| Android: review and save all eight forms | Passed |
| Existing 1.5.0 host loads 1.6.0 code/resources and native bridge | Passed, including new feature-only strings |
| Anonymous new-feature hash and live OTA channel | Passed: 1.6.0 / sequence 5 / 89 logical files |

This is a Drive-only feature release (sequence 5). It reuses the installed 1.5.0 host, model assets and Supabase configuration; no new installation APK is published. Validation uses the Android 14 x86_64 software emulator. OCR/preprocessing, typed schema and remote sync behavior are unchanged. The local preparation directory's installer copy is the unchanged 1.5.0 host, not a new 1.6.0 installer.

## Previous release evidence — 1.5.0

| Check | Result |
| --- | --- |
| App JVM tests, including opt-in live Supabase tests | 44 passed |
| Runtime JVM tests | 22 passed |
| Release tooling | 6 passed |
| Existing Room/schema/form consistency gate | Passed: 13 tables, 342 columns |
| Live database: all eight form types, all three child tables, upsert retry and removed child slot | Passed |
| Live Kotlin photo sync: upload, linked Record.record_images, repeat sync and byte-exact download | Passed |
| Live synthetic test data cleanup | Passed |
| Downloaded feature/resources/native bridge and background-download lifecycle on Android 14 | 4 passed |
| Anonymous download/hash validation of new feature and config; live Drive channel | Passed: 1.5.0, sequence 4, 89 logical files |

Version 1.5.0 uses host API 1 and Room 4. New OTA objects are the feature APK (12,751,422 bytes) and Supabase public configuration (127 bytes); unchanged models are reused. The ARM64 model-free installer is 56,747,772 bytes and retains the existing signing certificate. Background record upload runs while the feature is open and retries on next launch. Server-to-device sync, conflict resolution and closed-app retry scheduling remain TODOs. OCR/detection models and preprocessing are unchanged, so this is not a new OCR accuracy or phone latency benchmark.

## Previous release evidence — 1.4.0

The supplied PostgreSQL contract is reflected in `DATABASE_SCHEMA.md`, both Drawio pages, generated SQL/Kotlin, Room 4 and downloaded `models/database_schema.json`: 13 tables, 342 columns and 18 native PostgreSQL enum types. The Record image array is stored as JSON TEXT locally. Foreign keys use NO ACTION. The backend SQL also declares the private `sanad-scans` bucket.

| Check | Result |
| --- | --- |
| Document, diagram, exported Room schema and all eight JSON bundles | Passed |
| App JVM tests | 41 passed |
| Runtime JVM tests | 22 passed |
| Python OTA tools, including immutable metadata snapshots | 6 passed |
| Android: schema-3 upgrade retains all 13 populated tables and applies NO ACTION | Passed |
| Android: two saved originals survive input deletion and database reopening, byte for byte | Passed |
| Android: failed save leaves no copied photos or partial patient/record rows | Passed |
| Android: all 342 columns round-trip, constraints and rollback | Passed |
| Android: legacy schema-2 archive/import policy | Passed |
| Android: review, edit and save all eight form types with a retained photo | Passed |
| Host: downloaded feature, setup gate, native bridge and background notification lifecycle | 4 passed |
| Anonymous Drive downloads and hashes | Passed (live 1.4.0 channel, 88 logical files) |

The seven app instrumentation tests ran on an Android 14 x86_64 software emulator. Model weights, OCR routing and detection preprocessing are unchanged. This release validates schema, persistence and loading; it does not establish new OCR accuracy or physical-phone latency figures. The prior native compact-reader/classifier checks below still describe the preceding release, not a new full-page benchmark.

Only two unique OTA objects change from 1.3.0: feature code and database-schema metadata, about 12.8 MB combined. Existing weights are reused. Fresh setup remains approximately 3.1 GB of logical assets. The ARM64 model-free installer is 56,747,776 bytes, signed with the existing certificate and host API 1.

Original photos remain in app-private storage and are displayed from saved records. No backend credentials or authenticated storage adapter are configured; the SQL defines the private bucket but is not executed against a remote database. Existing schema-3 records did not store photo references; recovery is attempted only for exact-ID archived sources that are still readable. Unavailable originals are not invented. Nineteen previously unsupported capture positions remain explicit TODOs.

## Previous release evidence — 1.3.0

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
