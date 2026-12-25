# Checkbox, table-cell and printed-label training

Working directory: `ai/runs/structure-label-recovery/` (ignored training artifacts).
All inputs are existing local organizer/generated pages. Drive testdata is excluded.

The shared YOLO11n-OBB model has exactly two classes:

| ID | Class | Target |
|---|---|---|
| 0 | `checkbox_outline` | Printed checkbox boundary, regardless of checked state |
| 1 | `table_cell_outline` | Individual bounded table cell, including headers and merged cells |

Checkbox state and cell contents are outside this detector's targets. Isolated
section panels, specimen stamps and text contours are excluded. Ground truth is
extracted from black vector strokes in the organizer PDF, then transformed by
each generated page's recorded homography. Blue specimen handwriting and page
background fills are excluded from the outline graph. The MotherHistory template
has nine checkbox outlines and 91 table cells; Pregnancy has 354 table cells.

The eight printed-label models retain their existing class order and output
channels. Pregnancy starts from the previously improved checkpoint; the other
forms start from their existing pretrained checkpoints. The shared model reuses
the pretrained backbone with a two-class output head. Outline input is 1600 pixels
to retain small boxes; existing label input stays 1280 pixels. All are nano models.

Training includes original generated pages, perspective/rotation/zoom and lighting
augmentations, normalized outputs, blur/JPEG loss, and enlarged checkbox/table
crops. Every image transformation also transforms the polygon targets. Normalized
augmentation uses known synthetic geometry and the production preserving-canvas
and illumination code; it does not measure automatic page-registration accuracy.
Separate 24-case geometry checks cover actual upstream registration. Original
source-page splits are retained, including every derived crop/augmentation.

Preparation uses four bounded CPU processes. Training runs sequentially on one
GPU. The Arch-only launcher hides other drives; a 12 GiB reserve is enforced.
No source image, production asset or published release is overwritten.

Before long training, run 20 shared-model pilot epochs and eight pilot epochs per
label detector. Outline pilot gates require at least 70% recall and 80% precision
for each class at confidence 0.25 and polygon IoU 0.5. Label pilots require at
least 75% recall, no regression greater than eight percentage points against the
same pilot baseline, and at least 90% precision. Non-finite loss blocks training.
Pilots use separate train/validation source pages. Their previews and metrics
are retained for inspection. Passing these gates establishes a usable training
setup; it does not establish production accuracy.

Pretrained label pilots use a reduced 0.0001 learning rate. Bias warmup starts at
the chosen learning rate, avoiding the default 0.1 bias warmup that degraded the
first short MotherHistory trial. Rejected trials remain recorded; passing pilots
can be reused when resuming the queue.

Long training runs up to 120 epochs for shared outlines and 100 per label model,
with early stopping. Best checkpoints receive full validation/test evaluation,
ONNX export and executable-output checks. Each class needs 95% validation recall
and precision to pass the final quality gate. These are generated-data checks;
real camera and phone evaluation remain necessary before promotion.

The final automatic replay tests all eight forms with candidate label models,
using both reference and camera-distorted organizer development inputs. The shared
outline detector is evaluated separately: production structure fusion has not
yet been implemented. Exports stay in `training/candidate_assets/`, pending review.

| File | Contents |
|---|---|
| `data/provenance.json` | Source restrictions, split checks and dataset counts |
| `data/manifest.jsonl` | Source-page identity and augmentation seeds |
| `data/previews/` | Outline annotations on all forms and camera augmentations |
| `training/upstream/gate.json` | Actual registration checks across eight forms |
| `training/pilot_state.json` | Pilot progress and gates for all nine models |
| `training/long_state.json` | Long-run progress, estimated completion and final gates |
| `training/<model>/long_validation.json` | Per-class and per-form validation precision/recall |
| `training/<model>/long_test.json` | Independent generated-source test results |
| `training/<model>/export.json` | ONNX hash, classes, size and smoke-test outputs |
| `training/reference_pipeline/summary.json` | Full reference pipeline replay |
| `training/camera_pipeline/summary.json` | Full synthetic-camera pipeline replay |
