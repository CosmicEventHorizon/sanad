# Sanad OTA

The public channel folder is https://drive.google.com/drive/folders/1Y-L3LHy8uOTL13ETE94dcEdym1A3BFpv .

## Installed host and downloaded feature

Install **launcher**, not app. The launcher APK contains Android permissions, camera/inference/AndroidX libraries, the updater and the versioned `runtime` interface. It contains no models, form assets or Sanad feature classes. `app` builds the downloadable feature: the existing Compose UI, domain/application/persistence layers and detection/OCR pipeline. No framework rewrite was introduced.

`FeatureEntry` is the versioned Java/Kotlin boundary. `FeatureLoader` loads the uninstalled feature APK with `DexClassLoader`, with host dependencies resolved first. The feature has its own APK resources/context. AAPT stable resource IDs align shared library resources with the host. Release preparation checks every shared resource ID. Feature classes can add UI and Java/Kotlin behavior without installing another APK. New permissions, manifest components, native engines, or incompatible shared-library changes require a new host APK and a new host API version. Keep the host's shared dependency versions fixed for API 1.

The updater checks the public folder for exactly one `latest.json`, follows its Drive file IDs, and downloads immutable files to app-private content-addressed storage. Range downloads resume after interruption. Large-file confirmation pages are followed automatically. Every new file is checked for exact size/SHA-256 before activation; code is read-only before loading. Assets, templates, dictionaries, detector weights and readers all use the same OTA resolver. ONNX loads downloaded models directly from file; it does not copy them back into APK/cache assets.

All app features stay behind the setup gate until the latest compatible manifest and every required file are ready. A cold launch requires an online version check, including after models were downloaded. Offline cold launches remain locked under this requested strict policy. Idle home screens check every 15 minutes. Camera/OCR operations do not hot-swap modules mid-operation. Download failures retry automatically; Retry is optional. Updates never invoke Android's package installer.

Activation preserves the preceding release and shares unchanged model objects. Trial failures restore the preceding manifest and quarantine that failed release. **The strict latest-only gate stays locked if the newest release is broken; it does not silently enable an older release.** Publish a corrected higher sequence to recover. After a successful render/startup, objects needed by neither the current nor previous release are removed. Startup recovery is once per process so rotation does not falsely reject a trial.

## Build and prepare

From the project root (all commands use the Arch-only wrapper):

```sh
rtk proxy python ai/scripts/run_on_arch.py env ANDROID_HOME=/home/anon/.android_sdk ./gradlew :runtime:testDebugUnitTest :app:testDebugUnitTest :launcher:assembleRelease :app:assembleRelease
rtk proxy python ai/scripts/run_on_arch.py python ota/build_release.py prepare --release 1.3.0 --sequence 2 --out ota/dist/1.3.0
```

`ota/dist/1.3.0/` contains the signed model-free installation APK, feature APK, upload directory, upload plan, manifest template and release summary. Frozen ONNX weights use hard links, avoiding another 3 GB model copy. Mutable code and metadata are snapshotted so regenerating a source cannot alter an older staged upload. Preparation verifies model-free APKs and aligned resource IDs. Finalization verifies staged bytes again. The local release host uses the existing Android debug signing key to preserve update compatibility with installed Sanad demo builds; preserve that key for later host APK releases. This is a release build, not a debuggable build. Signing keys are never committed.

## Publishing to Drive

Upload only after authentication/public-download checks are available:

1. Upload each new object to the `drive_folder` specified in `upload-plan.json`; `drive_folder_id` identifies existing destinations from `ota/drive-layout.json`. Keep app feature APKs in `releases/<version>/features`. Models and their JSON files belong under `models/<FormName>/{detectors,configuration,templates}`; common readers, detectors, classifiers and configuration belong under `models/shared`. Keep release objects immutable and reuse existing uploads by filename/hash. **Do not put model files in the channel root**: keep the root small so its anonymous listing reliably includes `latest.json`.
2. Ensure the uploaded files inherit public read/download access. Test the files without cookies/sign-in, including a large specialist model and resumed requests.
3. Produce a JSON mapping of uploaded filenames to real Drive file IDs.
4. Run `rtk proxy python ota/build_release.py finalize --out ota/dist/1.3.0 --drive-map /path/to/ids.json`.
5. Upload/update the ordinary JSON file `latest.json` in the channel root **last**, preserving that file's ID on later releases. Do not convert it to a Google Doc. Keep exactly one file named `latest.json`.
6. Verify a fresh install completes setup, renders the downloaded UI, and scans a form. Verify a subsequent code-only release downloads no unchanged models.

Never publish `latest.template.json`, `upload-plan.json`, `fixture-manifest.json`, or local test fixture ZIPs as channel manifests. Each publication has a strictly increasing sequence. Do not modify an existing release in place.

The anonymous folder listing is used to discover the manifest without a Google API key/account in the app. Drive HTML changes, sharing changes and quotas can interrupt this channel; failures retain partial downloads and keep the app gated. A real public Drive download/first-run test is still required after publication.

## Device tests

`launcher` instrumentation verifies the setup gate, downloaded DEX, separate resources, native inference bridge and existing home UI. It loads a feature APK without installing that APK. The default fixture replaces the 2.8 GB specialist readers with explicit unusable placeholders and is **only a startup/module integration test**, not an OCR accuracy benchmark.

```sh
rtk proxy python ota/make_device_fixture.py --dist ota/dist/1.3.0 --output ai/runs/ota/startup-fixture.zip
rtk proxy env ANDROID_HOME=/home/anon/.android_sdk ./gradlew :launcher:assembleDebug :launcher:assembleDebugAndroidTest
rtk proxy adb install -r launcher/build/outputs/apk/debug/launcher-debug.apk
rtk proxy adb install -r launcher/build/outputs/apk/androidTest/debug/launcher-debug-androidTest.apk
rtk proxy adb push ai/runs/ota/startup-fixture.zip /data/local/tmp/sanad-startup-fixture.zip
rtk proxy adb shell am instrument -w -e fixture_zip /data/local/tmp/sanad-startup-fixture.zip com.sanad.app.test/androidx.test.runner.AndroidJUnitRunner
```

For full reader/pipeline benchmarks, generate the fixture with `--full`. Build/install the development app and its test APK; the custom test runner seeds all verified OTA objects before tests run. `ai/scripts/run_phone_dayone_validation.py --serial SERIAL --fixture-zip ai/runs/ota/full-fixture.zip` then exercises both scripts across eight forms, using the downloaded files. The released host APK is always built from `launcher`.

`ota/run_device_validation.py --serial SERIAL --fixture ai/runs/ota/startup-fixture.zip` automates host/test installation, fixture transfer and the four module integration tests, saving a log and JSON summary. It does not publish to Drive.

## GitHub release

Push source to main, then publish `ota/dist/1.3.0/Sanad-1.3.0-OTA.apk` as the installation asset. Never attach the large development feature APK as the installer. Only the stripped `feature.apk` and asset files belong in Drive. Direct local publishing requires authenticated GitHub API access. The SSH-triggered Actions workflow below supplies its own release token instead.


When local GitHub API login is unavailable, an SSH push to a temporary `release-upload/*` branch triggers `publish-ota-release.yml`. The branch carries the already signed public APK in parts below GitHub's per-file limit. CI reassembles it, verifies every part and the final SHA-256/model-free ZIP contents, and publishes with its `GITHUB_TOKEN`. No signing key is sent to CI. Delete the upload branch and its local worktree after independently verifying the release asset. Main retains only the workflow and verifier, not APK parts. User-requested production releases are published as normal latest releases after validation.


## ARM64 installer and background downloads (1.2.0)

The release installer targets `arm64-v8a` only. Debug builds can select an emulator ABI with `-PsanadTestAbi=x86_64`. `launcher/resource-ids.txt` pins shared resource IDs so the existing published feature APK remains compatible when host UI resources are added. Native engines and host API 1 are unchanged. Installer 1.2.0 therefore uses the existing Drive feature release 1.1.0; no models or feature files need republishing or downloading again if already cached.

An Android `dataSync` foreground service owns OTA transfers. Closing/backgrounding/recreating the Activity does not cancel them. Its low-priority notification shows progress and offers Pause/Resume; a completion notification opens Sanad. Notification permission is requested once on Android 13+. Transfers still run if the user declines that permission, but Android then controls visibility in its active-apps interface rather than the notification drawer.

Downloaded partial objects remain on disk and are resumed after interruption/process restart. The service keeps a bounded, renewable partial wake lock during transfers and releases it while waiting/retrying or when stopped. Android 15's six-background-hour service timeout is handled by saving the paused state and stopping promptly; bringing the app back/resuming continues from partial data. User force-stop and device/OEM restrictions still take precedence.

Progress totals count only missing unique content objects; unchanged models use no download data. The manifest file ID is cached after discovery, so later checks fetch the small JSON index directly instead of the much larger Drive folder HTML. A missing/inaccessible cached index is rediscovered. Current strict startup version checking remains enabled.

The device validation runner now includes four Android tests: setup gating, loading the existing downloaded feature/resources/native bridge, background transfer progress across Activity recreation/destruction with notification Pause/Resume, and completion notification while backgrounded. The lifecycle tests use controlled small transfers and never redownload the multi-GB model pack. Channel downloads and hashes were separately verified against all 84 published objects.

## Relational schema release (1.3.0)

Drive sequence 2 publishes the canonical eight form names, schema version 3 metadata and typed Room implementation. The 1.3.0 installer keeps host API 1 and the background OTA service. Existing model weights are reused by SHA-256 even though form paths have changed. The release delta is approximately 14 MB for users whose objects are already cached. Fresh setup still requires the complete approximately 3.1 GB logical asset pack.

Generate a local fixture from the prepared 1.3.0 release and run `ota/run_schema_validation.py --serial SERIAL --fixture PATH --output PATH` against the development app. It exercises six Android tests, including native OCR of a pipeline-generated crop; then use `ota/run_device_validation.py` to verify the downloaded feature through the host. Neither test fixture should ever be uploaded to Drive.

A feature-manifest rollback does not undo a Room database migration. After schema version 3 is installed, recovery requires a compatible forward release; the original version 1/2 rows remain in the private migration archive.

## Drive model folders

All eight canonical form folders live under `models/`. Each has `detectors/` for form-specific ONNX files, `configuration/` for anchors/grammar/spec/template JSON and `templates/` for registration images. `models/shared/` holds common detectors, classifiers, reader-specific OCR folders, shared dictionaries and configuration. Identical files used by multiple forms remain shared objects. Immutable hash filenames distinguish versions; each release manifest selects the exact file IDs.

Physical Drive folders differ from logical app asset paths. Moving files within the public channel preserves their IDs, bytes and app compatibility. Keep the root `latest.json` in place with its existing ID. Release folders contain code, their manifest and release notes; their manifests reference model objects under `models/`. Folder reorganization requires no APK or OTA sequence change.

Feature packages, including historical versions, belong only in `releases/<version>/features/`. There is no top-level `features/` folder. The original 1.1.0 feature folder was moved intact, preserving folder/file IDs and existing download links.

## Scanned originals and schema 4 (1.4.0)

Drive sequence 3 publishes Room schema 4: 13 tables, 342 columns, shared enum types matching `schema/postgresql.sql`, and default NO ACTION foreign keys. Record image references are a nullable list stored as JSON TEXT in SQLite and native TEXT[] in PostgreSQL. Original images are streamed into app-private files before a successful record save. Records show their saved originals; deleting the temporary camera/gallery input does not delete these copies. Failed saves clean up their copied images.

Database versions 1/2 migrate directly to 4 with the existing private archive policy; version 3 rebuilds all 13 tables transactionally without deleting rows. Schema 3 did not store photo URIs, so previously lost originals cannot be reconstructed. Recovery from archives only uses exact record IDs and still-readable original URIs.

The supplied SQL creates the private `sanad-scans` bucket for a future authenticated backend. This app release stores scans locally; backend credentials/synchronization are not configured. Patient photos never enter the public model release folder. Downloaded feature rollback does not undo database migrations; recovery requires schema-4-compatible code.

## Supabase record and image sync (1.5.0)

Drive sequence 4 adds record/photo uploads through the project's publishable key. The versioned `models/supabase.json` config lives under `models/shared/configuration` in Drive; no secret key is packaged. Local Room remains available offline. Pending records retry every minute while the feature is open and again on startup. Uploads follow Patient → Record → subtype → children, then upload originals to the private `sanad-scans` bucket and link `record_images` only after successful uploads. Repeated sync uses unique keys and reconciles deleted child slots. Server-to-device sync, conflict resolution and closed-app scheduling are not implemented.

The host API, shared resource IDs, Room schema 4, model weights, OCR routing and camera preprocessing stay compatible. Only the feature APK and 127-byte backend config are new OTA objects, about 12.8 MB. The release uses the existing ARM64 model-free installer signing certificate.

## Collapsible form review (Drive feature 1.6.0)

Sequence 5 replaces the feature APK only. Clinical accordion sections and independent history/visit rows reduce scrolling in review and saved records. Pregnancy visit fields are split into smaller clinical sections; schema keys and stored values are unchanged. The save action stays fixed, invalid fields reopen their section, and collapsed headers show filled/uncertain counts. English/French section titles and expansion accessibility state are included.

This is a Drive-only feature release. The existing 1.5.0 installed host and model objects are reused; no APK reinstall or GitHub APK release is required. The preparation tool's local installer copy is the unchanged 1.5.0 host and is not published as a new 1.6.0 installer. Host API 1 and all 1,871 shared resource IDs remain compatible.

## Patient sessions and printed French titles (Drive feature 1.7.0)

Sequence 6 adds a patient-details page before capture/import. CIN and name are selected once, all forms in that session use the same patient, and Save returns to the patient page. Finish patient clears the active selection for the next person. App-private session preferences retain active details and saved-form links; no new Room tables or public patient configuration files are introduced. In-flight captures and review saves validate the session token, so late results cannot be assigned to a different patient. Review identity is read-only; a differing OCR CIN is flagged for checking.

Form headings in review, saved-record views and the session form list use the French headings verified from the local forms/01–08 PDFs, independent of UI language. Internal form identifiers, schema 4 and model assets are unchanged. This remains a Drive-only API-1 feature update for the existing 1.5.0 host; no new APK installation is required.

## Patient homepage and saved profiles (Drive feature 1.8.0)

Sequence 7 replaces the feature APK only. Home is patient entry plus a searchable saved-patients list. Opening either a new or saved patient shows all historical forms with the sole Scan/Import controls; Back clears selection and returns home. Patients persist and synchronize before their first form. Exact patient IDs preserve existing record ownership, including legacy profiles with the same CIN. Existing Room version 4 and model files remain unchanged.

Review and saved records offer Collapse all, including nested visit sections. The redundant hints, tagline and initiative footer are removed. Last synced shows a persisted timestamp only after a complete successful upload cycle; failed/idle cycles do not advance it. Patient-only edits synchronize without re-uploading unchanged record photos. This uses the existing 1.5.0 API-1 host without APK installation.

## Saved scan viewer (Drive feature 1.8.1)

Sequence 8 fixes image taps after OTA: a separate photo Dialog recreated a host resource context and could not resolve the feature's Close string. Saved scans now open an in-activity full-screen viewer, preserving downloaded resources. Pinch zoom (1–6×), bounded pan, double-tap, reset-to-fit and Close/Back are supported. Decoding is off the UI thread and bounded to a 3072-pixel side. Only the feature APK changes; host 1.5.0, originals, models and Room version 4 remain unchanged.

## Camera recovery and Pregnancy labels (1.9.0)

Sequence 9 publishes camera boundary checks, local label geometry, handwriting
matching and line/script routing fixes, camera-trained compact Latin/Arabic readers,
a tiny checkbox classifier, and the new Pregnancy label detector. Other form label
detectors and specialist number/date readers are reused. The model-free ARM64 host
installer is version 1.9.0 (11), with host API 1 and Room schema 4 retained. Existing
compatible hosts receive the feature and changed assets automatically.

On the held-out Drive Pregnancy photo, label classes increased 19→40 and assigned
text fields 46→97. Header cropping and OCR/date errors remain; this release does
not establish production accuracy or a phone latency target. Drive testdata was
used for evaluation only. See `docs/CAMERA_RECOVERY.md` for training provenance.

## Clear labels, complete fields and transcription review (Drive feature 1.10.0)

Sequence 10 publishes external English/French input labels with units, all schema
fields available even when a scan omits them, and a shared typed grammar/range
catalog used in OCR, manual edits and saved views. Pregnancy has nine visits with
31 editable fields each plus its overview. Structural row identifiers remain in
headings and MotherHistory CIN remains in the patient identity section.

Malformed numeric text such as 2Z0 requires correction before a typed save.
Unusual values lower confidence to at most 0.3 and remain saveable after review;
they are never clamped or guessed into a normal range. Explicit platelet units
convert to /µL, while ambiguous bare values keep their original scale and are
flagged. Range bands are transcription heuristics, not diagnostic thresholds.
See `docs/FIELD_REVIEW.md` and `schema/field_review.json`.

This is a Drive-only update for the existing 1.9.0 API-1 host. Model weights,
Room schema 4 and the host installer are unchanged. Preparation's installer copy
is still the unchanged 1.9.0 host and is not published as a 1.10.0 APK.

## Full-frame camera recovery and compact readers (1.11.0)

Sequence 11 updates the feature, all eight label detectors, shared outline
detection, compact Latin text and number/date readers, and their configuration.
Page registration retains visible headers/footers, and handwriting/outline/label
evidence refines crops. Ambiguous values remain reviewable. Nested review panels
start collapsed whenever their parent is reopened. Host API 1 and Room schema 4
remain compatible with installed hosts; existing SANAD installations update by OTA.

The signed ARM64 model-free installer is 56,747,776 bytes. Existing 1.10.0 caches
download approximately 131 MiB of changed objects; a first setup still requires
the complete model pack. Features remain under `releases/1.11.0/features`, with
model/configuration objects under their respective model folders. The immutable
manifest is archived in `ota/releases/1.11.0.json`.

The final existing-host phone validation tested 32 form/quarter-turn combinations:
all field values were orientation-invariant and all cases were below 30 seconds
(maximum 17.975 seconds). This small Latin camera cohort still has significant
handwriting errors, particularly names, dates and unit suffixes. Latency and
checkbox success do not establish production-grade OCR. See
`docs/PRODUCTION_CAMERA_RECOVERY.md` and `ota/PRODUCTION_CAMERA_VALIDATION.json`
for separate written-field, blank and printed-choice results and fixture limitations.

Final activation on the development phone reuses already verified candidate files
through the actual public OTA manifest. No host APK replacement or direct model
transfer is needed. Evaluation fixtures and transcriptions never enter the public
manifest or GitHub release.

## Always-on outlines and sparse label recovery (Drive feature 1.11.1)

Sequence 12 changes only the feature APK, approximately 12.9 MB. All model objects,
host API 1, resource IDs and Room schema 4 are reused. The installed host and
GitHub installation APK remain 1.11.0; no host replacement is necessary.

The shared checkbox/table-cell detector now runs even when full page alignment
fails. Visible labels can establish a conservative similarity estimate and infer
missing label positions; field confidence remains limited by registration quality.
Without registration, label-relative outline association can still refine crops.
Unassigned outline detections cannot erase handwriting evidence without a
checkbox-field association. See `docs/SPARSE_LABEL_RECOVERY.md` and
`ota/SPARSE_LABEL_VALIDATION.json` for the fault-injection and all-eight-phone
checks. Ordinary testdata readings remain unchanged, including existing OCR errors.
