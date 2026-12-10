The active Android pipeline now uses the original DayOne project's eight-form
models. The application still uses its existing catalog, ScanService, processing
service, editable review, repository and sync layers. All form fields, including
table cells, are retained in review and persistence. Patient identity can be
entered separately when a form does not contain those details.

Stage models only on the Arch filesystem:

```sh
rtk proxy python ai/scripts/run_on_arch.py /home/anon/.pyenv/versions/3.11.11/bin/python ai/scripts/port_dayone_models.py
rtk proxy python ai/scripts/run_on_arch.py ./gradlew :app:assembleDebug --offline --console=plain
```

Install `app/build/outputs/apk/debug/app-debug.apk`. It contains every required
model and is about 3.3 GB. The APK finalizer streams the frozen weights directly
into aligned ZIP32 assets, verifies their SHA-256 hashes and verifies the APK
signature. No model-import step or settings button is needed. Original local
weights are hardlinked into the project to avoid duplicating them. Release APKs
are bundled too and remain unsigned for the normal release-signing step.

Latin and Arabic handwriting are routed automatically. Dates and numeric schema
fields always use dedicated fine-tuned readers. Routing uses the crop script classifier,
tries both text readers for uncertain crops, and retries a text reader that emits
generation artifacts. Ambiguous outputs are flagged for review. Readers are
processed in batches with one encoder/decoder pair in memory at a time.

The processing order remains page orientation and standardization, label YOLO,
handwriting YOLO, field matching, tight handwriting crops / individual checkbox
crops, OCR routing, and schema parsing. The source model pack's label coordinates
are converted from center-relative to the newer pipeline's top-left-relative
convention. Every printed detector class and schema field is preserved. Unit
conversions use the source field rules; explicit A/B blood pressures can supply
both components. No expected clinical values or test-answer substitutions are
used.

Run automated unit, Android build, full-page and recognition-quality checks:

```sh
rtk proxy python ai/scripts/run_on_arch.py /home/anon/.pyenv/versions/3.11.11/bin/python ai/scripts/test_all_forms_pipeline.py
```

Add `--reuse` to regenerate evaluation from saved inference. It preserves measured
inference time and marks reused cases; it does not rerun OCR. Exit 2 means the
functional checks ran but the recognition quality gate failed. The current Arabic
reader fails this gate. A functioning Arabic route is not evidence of reliable
Arabic handwriting recognition. Nonblank text is reported separately so blank
table cells do not obscure OCR failures.

Reports and examples are in `ai/runs/dayone_examples/index.html`, the first eight
organizer examples in `ai/runs/dayone_port_final/index.html`, transformed examples
in `ai/runs/dayone_camera_validation/index.html`, and the Arabic test in
`ai/runs/dayone_arabic_validation/index.html`. Transformed examples exercise
quarter turns, perspective, shadows and clipped page borders; they are synthetic
transformations of organizer pages, not fresh phone photographs. Selected demo
examples are explicitly selected and are not an unbiased accuracy estimate.
Crop galleries show only OCR and checkbox classifier inputs.

Organizer references are provisional PDF-vector annotations. Some fail to count
visible black checkbox ticks. Keep their unmodified scores, and inspect documented
reference conflicts rather than treating every discrepancy as a model failure.
No organizer examples are used for model training or checkpoint selection here.

To collect exact Android runtime evidence, install the bundled APK and run
`AllFormsPipelineInstrumentedTest`. It uses the same eight selected examples,
calls the actual form classifier and processing services, and writes
`files/dayone_device_validation.json`. The test APK is built by the automated
script. Actual device results are in `ai/runs/phone_dayone_install/index.html`:
all eight pipelines completed on a DOOGEE S200 Plus with 16 GB RAM. Peak sampled
PSS was about 1.2 GiB and peak RSS about 1.4 GiB. This does not qualify a physical
4 GB device. Processing ranged from 23 seconds to 7 minutes 44 seconds, so larger
forms miss the speed target. Individual OCR discrepancies remain documented.

`AllFormsReviewInstrumentedTest` replays real device OCR values through review,
editing and actual Room persistence in an isolated in-memory database. All eight
forms passed. The common required visit date is visible and editable for every
form; consultation or delivery dates populate it when present. Existing patient
records are not used for these save tests.

Model provenance and redistribution notices are in
`app/src/main/assets/MODELS.md`. In particular the imported Arabic Nougat weights
are GPL-3.0. Large model binaries and generated archives remain excluded from Git.
