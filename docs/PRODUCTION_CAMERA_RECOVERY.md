# Camera pipeline recovery

December 25, 2026, release 1.11.0. Reports and evaluation-only photos are in
`ai/runs/production-completion/`. Recognition is still below the requested
near-perfect target. Do not describe latency gates as accuracy qualification.

## Boundaries

- Drive testdata, its crops and manual transcriptions are evaluation-only.
- Earlier training used organizer material, source-disjoint GNHK handwriting, generated
  numbers/dates and broad French vocabulary/font renderings. Source groups are
  disjoint across training and validation. Public MIT Teklia RIMES training material
  now supplies real French handwriting, with official splits preserved. Gold text
  supplies labels; an offline reader aligns and confirms isolated words. Multiline
  and mismatching crops are excluded. French wordfreq/RIMES attribution accompanies
  the character prior.
- Heavy jobs run through `ai/scripts/run_on_arch.py`. Other drives are hidden;
  Arch retains a 12 GiB reserve. The recovery-backup directory is on Arch despite
  its historical name. Old manifest paths to other drives are remapped to exact
  existing Arch copies or skipped.
- Preserve the installed SANAD and patient records. Final delivery uses OTA.
  Rehearsals use an isolated private store, reuse installed weights and download
  changed objects through the real updater with a test-only pinned HTTPS channel.
  Only the separate instrumentation APK is installed during validation.

## Upstream changes

The page pipeline corrects orientation, detects labels on the complete frame,
then attempts robust label registration, template/ORB registration and a
whole-frame fallback. Canonical offsets and a bounded expanded canvas preserve
headers, footers and visible content outside the nominal page. The 32-case
rotation gate (eight photos at four quarter turns) passed orientation, form-family
classification and label/match consistency. A separate full on-phone OCR gate also
ran all 32 cases: every field result was identical and every form was below 30 s.
One rotated form had minor crop-PNG hash differences without changed readings.

All eight long label-detector jobs and the shared two-class outline job finished
and passed their generated validation/test gates. Shared outline test recall is
99.986%; label recall is 99.8–100%. These generated metrics are not real-camera
recognition accuracy. The shared classes are checkbox outlines and table-cell
outlines; checkbox state still uses the separate small classifier.

Observed outlines, nearby label offsets and handwriting detections refine actual
field geometry. Colour recovery preserves faint connected strokes, excludes
checkbox ink and weak printed-label fringes, and assigns whole components to
fields. Confident single-line handwriting evidence prevents neighbouring-row
letters from entering free-text crops. Black ink retains the neural path.

Missing capture geometry is enabled only where it exists on the original printed
layout: identity/contact fields, parturient/patient names and postpartum controls.
Reused printed-label classes have explicit TODO comments for future dedicated
training classes. Controls absent on a printed variant remain unsupported/null.

## Readers and decoding

All Latin form profiles use compact CTC readers. Latin numeric/date crops have a
separate fine-tuned reader. Existing Arabic readers/routing remain available.
Large autoregressive specialists are bounded fallback readers, not the default
for every cell. Models load sequentially. CPU ONNX ALL optimization with up to
four threads passed output-parity and physical latency checks; NNAPI is not
selected because its tested numerical differences were too large.

An open character-context prior uses training transcriptions only and scores any
string; it is not a list of expected field answers. Numeric/date decoding uses
CTC paths and the schema alphabet. Changed readings require review. No range is
used to force a normal value. Partial dates retain the written year/day/month;
no century or missing year is invented. Explicit blood-pressure pairs provide
both components. Slow retries have a two-call/eight-second budget, including
decoder-loop deadlines; incomplete or empty retries cannot erase the initial
reading.

Isolated symbol recognition must explain the visible foreground and pass stroke
geometry/topology checks. This prevents a coloured letter fragment or underline
from becoming a high-confidence cross/minus. The expanded independent stroke gate
has 2,560 positive samples with no false blanks, 1,024 empty-paper controls with six
false ink detections, and zero held-out words interpreted as symbols. A separate
1,024-sample Arabic gate had no false blanks or symbol substitutions. Additional
tests cover slanted dashes and ordinary letters/digits across eight fonts.

Checkbox fusion uses actual interior stroke evidence. Paper specks cannot become
confident positives; a coherent blue mark contradicting the CNN is retained with
low confidence for review. Evaluated checkbox states are correct across all eight
camera fixtures. Blank and handwritten fields are reported separately.

## Training qualification

| Reader / cohort | Previous CER | Pilot CER | Long CER |
|---|---:|---:|---:|
| Latin, overall | 19.23% | 17.88% | 15.83%, rejected organizer regression |
| Latin, real handwriting | 41.34% | 34.89% | 29.40%, same rejected candidate |
| Numeric/date, overall | 9.68% | 8.10% | 6.99% |
| Numeric/date, real handwriting | 33.63% | 25.66% | 23.56% |

The original numeric/date long training completed, qualified and exported. Later
source-qualified adaptations are described below. The original Latin mix had
60,000 training examples; numeric/date had 23,600. The Latin continuation finished at CER 15.83%, improving
most cohorts, but failed its organizer regression limit (13.20% vs pilot 12.10%).
It is retained for analysis and is not selected. A separate real-French pilot
passed: overall 19.27→18.59%, real-French 23.26→18.89%, camera 23.32→22.50%,
under its expanded three-condition validation. Its six-epoch continuation and
numeric adaptations have finished. The clean Latin adaptation is selected locally;
the public channel remains unchanged. See the newer qualification record below.

A measured OpenCV/DataLoader oversubscription fix reduced four-worker augmentation
from 7.97 s to 2.27 s for 320 images. Training improved from roughly 45–50 to 160
samples/s, with no changes to training examples or labels. Per-worker OpenCV uses
one thread. Best weights and training provenance are preserved.

Rejected experiments include global ink whitening, global illumination flattening
at inference, frozen readers at taller input resolutions, and additional numeric
text-reader retries without a clear independent benefit. Do not enable an
experiment merely because it helps one evaluation photograph.

## Physical phone measurements

S200 Plus, existing installed host. Baseline public 1.10.0 took 103.853 seconds
for Pregnancy and 43.561 seconds for MotherHistory. Candidate 14 measured:

| Form | Seconds |
|---|---:|
| RecordDetails | 4.527 |
| MotherHistory | 12.970 |
| Pregnancy | 18.638 |
| Delivery | 4.560 |
| MotherEarlyPP | 4.069 |
| NeonateEarlyPN | 4.399 |
| MotherLatePP | 4.081 |
| NeonateLatePN | 5.080 |

Pregnancy and MotherHistory use the original camera JPEGs already on the phone.
The other six camera fixtures use lossless copies of Android-equivalent decoded
pixels, downloaded once into the isolated evaluation store. Report this cohort
distinction; these six measurements do not include original large-JPEG decoding.
Eight existing reference examples were also below 30 seconds. Candidate 17 is a
subsequent diagnostic run, not the final release qualification.

## Reproduction and completion

- `audit_camera_pipeline.py`: immutable asset snapshots, intermediate outputs and
  source hashes before/after replay. Require `source_unchanged_during_replay` for
  final results.
- `score_camera_audit.py`: separate manual ledger, field-level error categories,
  nonblank text accuracy, blank accuracy and checkbox accuracy. Never imported by
  inference/training.
- `qualify_stroke_evidence.py`, `qualify_ctc_decoding.py`,
  `qualify_numeric_paths.py`, `qualify_camera_rotations.py`: independent controls
  and explicitly separated evaluation gates.
- `InstalledFeaturePipelineTest`: benchmarks downloaded feature code/models,
  optional actual OCR/checkbox input crops, no record writes. Diagnostic I/O runs
  are not the final latency benchmark. No phone unlock code is stored in reports.
- `stage_local_ota_validation.py`: local isolated OTA rehearsal only. Its extra
  `config/evaluation` fixtures must never enter a public manifest.

The final model/source selection and physical results are recorded below.
Publish only the compatible Drive feature release whose exact hashes were tested.
Keep `latest.json` unchanged until immutable uploads and public downloads pass.
Reuse already validated phone objects during final activation, then verify the
normal app and unchanged patient data. Restore the original screen/stay-awake
settings saved in `device-settings.json`, and remove only isolated test artifacts.
Report remaining errors plainly; current text accuracy is not production-grade.

## Additional qualification, December 25

- Mixed French character prior at unchanged weight 0.2: source-disjoint validation
  CER 15.86→15.45%; separate test 18.51→17.57%. Real-French test 16.15→10.39%.
  English test regressed 0.58 percentage points, within the preselected 1-point
  cohort limit. Higher weight 0.3 was rejected for French font regression.
- Border-rule inpainting was rejected: numeric CER 6.35→6.46%, real handwriting
  21.26→22.64%, despite a small organizer gain. No inference cleanup was enabled.
- Reusing Latin outputs from Arabic readers was rejected. All calibrated variants
  failed to improve overall held-out recognition; script routing stays unchanged.
- Ink evidence now distinguishes flat neutral gray printed blocks from writing by
  local contrast; light/coloured paper and blue handwriting retain their previous
  paths. Shaded-cell/noise controls and held-out positives are evaluated separately.
- Main Python suite: 66 tests passed, including original capture-map consistency.
  The canonical schema capture map now includes the newly supported printed fields.
  OpenCV-version differences revealed f→plus and V→tick false positives; stricter
  plus-axis coverage and asymmetric check arms preserve ordinary letter recognition.

## Later source data and qualification

GNHK inspection found neighboring untranscribed ink even in word crops. Evaluation
crops now use rectification from gold polygons on verified Arch backup copies.
Subsequent clean adaptation excludes GNHK training entirely. Some ambiguous GNHK
evaluation labels remain, so these are regression controls rather than a perfectly
clean general benchmark. Historical runs retain their original provenance.

RIMES isolation preserves official splits and original gold text. It uses a reader
to confirm single-word isolation, so that reader's performance on the selected
subset is biased and must not be presented as an unbiased public benchmark.
MNIST compositions preserve train/test source image identities and divide official
test glyphs between validation and test. Writer independence is not established.
The current mixes contain 43,067 clean Latin examples and 47,603 numeric examples.

Each following row compares identical cohorts/seeds/preprocessing within that row.
Do not compare percentages between different cohort definitions.

| Experiment | Baseline CER | Candidate CER | Decision |
|---|---:|---:|---|
| Real-French Latin continuation | 18.59% | 16.93% | Qualified |
| Clean Latin adaptation, repaired controls | 16.87% | 16.65% | Qualified; no speculative long run |
| French numeric pilot | 6.60% | 6.19% | Qualified |
| French numeric continuation | 6.19% | 6.46% | Rejected |
| Genuine-digit numeric pilot, expanded controls | 6.47% | 5.74% | Qualified |
| Genuine-digit numeric continuation | 5.74% | 5.50% | Rejected real-handwriting regression |
| Numeric checkpoint interpolation | 5.74% | 5.28% | Rejected camera regression |

Numeric interpolation improved genuine-digit CER 5.20→3.11% and passed all source
cohort limits, but changed a correct 40 to 4 in the camera Delivery example.
It failed the complete pipeline nonregression gate. The genuine-digit pilot is
retained. Source gains alone do not establish that a model should ship. Equal-
posterior CTC ensembles for both Latin and numbers also failed independent gates
and were not selected. No further long training was launched after these results.

## Additional bounded inference paths

A geometric blood-pressure recovery uses an observed detached slash only when
the full OCR reading lacks an explicit pair. Both source-pixel groups must read
as numbers. The original text remains available and the changed reading needs
review. Ambiguous/joined delimiters are left unresolved. Independent controls had
zero false splits among 2,048 unslashed samples; source OCR CER improved
7.91→7.58% without font regression. No arbitrary long number is split by its range.

Latin numeric/date horizontal sampling at 1.5× passed separate date and mixed
numeric controls. Input shape stays 48×640. No global border inpainting was enabled.

The small MIT PyLaia French handwriting adaptation failed primary-reader gates.
As a strict int8 secondary reader it improved separate source validation/test
cohorts, but changed no readings in the eight-camera-photo phone A/B. It cannot
replace winning Arabic text or change any digit run. High candidate confidence,
coherent Latin text and comparable length are mandatory. There is a 12-crop,
three-second budget after numerical/script selection. Changed readings retain the
original raw text and are capped at review confidence. Attribution ships with it.
A second Latin Paddle checkpoint as an alternative failed both source splits.

Android pen-mark resizing now preserves the same sampling scale as Python.
Passing only rounded destination dimensions changed skeleton tips and caused
unstable plus/cross recognition. A failed 64-pixel reading can recover only if
56- and 72-pixel readings agree. Slightly bowed crosses still need four endpoints
and an intersection central in both axes. A looser variant that read K as X was
rejected by font controls. All 66 Python tests and Android JVM checks pass with
the selected stricter policy.

## Current phone and accuracy limits

Later physical candidates process Pregnancy in about 18 seconds, MotherHistory
in 13 seconds, and other forms in 4–5 seconds. The largest two forms peaked at
1,066,452 KiB sampled process PSS, approximately 1.02 GiB. This is a process sample,
not a guarantee for every handset or every Arabic/specialist route. The original
JPEG/decoded-fixture timing distinction above still applies.

Current desktop written-field accuracy is 91/106 for Pregnancy and 27/38 for
MotherHistory. RecordDetails and Delivery contain few written fields and several
errors. Early PN and both maternal PP examples are correct but have few handwritten
entries. Names, dates, crossed-out writing, joined pressure separators, and units
remain difficult. These results are not near-perfect production recognition.
Blank fields and printed choices are counted separately in the field ledger.

The final frozen 32-case phone gate passed: all eight forms at 0/90/180/270 degrees
produced identical field values, and every case stayed below 30 seconds. Maximum
elapsed time was 17.975 seconds. Final desktop sources were unchanged during replay.
Python tests: 66; OTA builder tests: 6; Android JVM tests: 81 app plus 22 runtime,
all passing. Public artifact hashes exactly match phone candidate 30. The installer
signature and model-free contents are verified, with 1,871 compatible resource IDs.

| Form | Phone seconds, original orientation | Correct written fields |
|---|---:|---:|
| RecordDetails | 4.714 | 2/5 |
| MotherHistory | 13.000 | 27/38 |
| Pregnancy | 17.927 | 90/106 |
| Delivery | 4.596 | 3/6 |
| MotherEarlyPP | 3.720 | 1/1 |
| NeonateEarlyPN | 4.192 | 4/4 |
| MotherLatePP | 4.059 | 7/7 |
| NeonateLatePN | 5.235 | 10/12 |

Written-field comparison normalizes case, accents and whitespace; symbols are
compared explicitly. Printed choices, fixed row numbers and blank fields are
excluded from these written-field counts. All evaluated checkbox states and blank
fields were correct. The small numbers of written fields on some examples limit
what their perfect scores establish. Arabic routing is retained, but this camera
accuracy cohort is Latin and does not establish Arabic camera accuracy.

`ota/PRODUCTION_CAMERA_VALIDATION.json` contains aggregate measurements, and
`ota/releases/1.11.0.json` pins the exact public artifacts without evaluation photos
or transcriptions. Preserve normal record/image inventories, use actual public OTA
on the installed phone, restore device settings, and keep evaluation fixtures private.
