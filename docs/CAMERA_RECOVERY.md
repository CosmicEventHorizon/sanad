# Camera pipeline recovery

Development/training artifacts: `ai/runs/camera-recovery-v2/` (ignored by Git).
Google Drive `testdata` is excluded from this work.

| Change | Check |
|---|---|
| Paper-boundary contrast prevents cropping an inner table as the page | Synthetic inner-table/outer-page regression tests |
| Template sizes follow local detected-label displacement | Local geometry tests; 24 independent organizer/camera variants |
| Word grouping tolerates curved baselines, protects adjacent fields | Matcher regressions |
| Numeric windows accept complete units and pressure pairs | Matcher and reader-routing tests |
| Clearly separate text lines are read separately | Line segmentation tests |
| Both text scripts are considered; mixed-script output is penalized | Routing regressions |
| Text results inform numeric readers without forcing every text field to one language | Full pipeline replay |
| Optional tiny ONNX checkbox classifier replaces the position-sensitive linear model | Separate generated-form splits and actual organizer pipeline crops |

Training uses local labeled crops from all eight forms plus numbers/dates. Source-document groups
remain disjoint. Camera degradation is generated online; fixed degraded validation crops are
separate. Missing files/unsupported characters are recorded in `data/provenance.json`.

Run commands through `python ai/scripts/run_on_arch.py` to hide other drives and enforce the
12 GiB free-space reserve. `run_camera_recovery_long.py` requires successful upstream, pilot,
checkbox, full-pipeline and Android build gates before training Latin and Arabic sequentially.
It exports ONNX, evaluates validation and original test splits, and replays all eight forms.
Results are staged for review; it never publishes a release or overwrites deployed assets.

`long/state.json` records progress/failures; `long/*_validation.log`, `long/*_test.log`, and
`trained_candidate_pipeline/summary.json` hold the final automatic checks.
These generated/organizer checks do not establish real-camera production accuracy or phone latency.

## Released candidate (1.9.0)

The promoted files are the gated 25-epoch Latin and Arabic camera readers, the small
checkbox classifier, and the 80-epoch Pregnancy label detector. Training excludes
Drive testdata. Pregnancy held-out generated validation/test label recall was 100%;
this does not establish camera accuracy. On the unchanged Drive Pregnancy photo,
detected label classes rose from 19 to 40 and matched handwriting fields from 46
to 97. All 30 visible row and nine column label classes were recovered. The current
page crop still removes the header; OCR/date errors remain. No phone latency or
production accuracy claim is made. Canonical schema, Room version and host API stay
unchanged. Model binaries are distributed through the immutable OTA manifest.

## Non-clipping page canvas

Template alignment is estimated/scored in canonical space, then the original
photo is rendered into a canvas containing both the canonical rectangle and all
projected source corners. Output dimensions can exceed 1654×2339. Canonical field
references receive the same translation as the pixels, including synthesized
anchors and local checkbox/text geometry. They are not scaled. Rotation retries
compose their source rotation into the reported homography before this fit.

Android PageWarpCanvas and Python preserving_canvas share the same 4096-side /
8-megapixel output budget and horizon/finite-coordinate guards. An unsafe
transform uses the existing page/deskew fallback; the input is never rejected.
Anchor registration also preserves source bounds. Deskew expands its canvas and
only uniformly reduces oversized outputs. Extra margins may remain when page
borders are uncertain; visible form pixels take priority over a tight crop.

The MotherHistory camera replay retains the previously clipped bottom line in a
2139×2741 output with canonical offset (112,131). This fixes page clipping;
remaining curved-table assignment and OCR errors are separate. Regression checks
cover footer pixels, frame corners, canonical-coordinate shifts, oversized/invalid
warps, and 24 independent organizer perspective/borderless cases across eight
forms. No detector or OCR model training is part of this change.
