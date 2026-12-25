# Form classification with printed-title evidence

SANAD first corrects EXIF/document orientation and obtains all eight probabilities
from the existing whole-image classifier. A shared, one-class YOLO11n OBB detector
then locates the printed form heading, including the mother/newborn subtitle when
present. Its 1024-pixel input runs before form-specific standardization or models.
There are no template coordinates or hard-coded heading crop positions at inference.

Each detected heading is rectified, split into printed lines using local contrast,
and read by a separate compact pretrained PP-OCRv5 Latin recognizer (about 8 MB).
The row projection also scales to the strongest text row, so a thin photographed
page edge cannot join a main heading to its short mother/newborn subtitle. Small
vertical padding retains accents. This is an image rule shared by all forms.
The title reader uses no handwritten-field grammar, character prior, or patient
values. It can try the reverse reading orientation when the first reading is weak.
Ordinary scans do not save intermediate title crops; diagnostics are explicit.

The printed words supply only their observable distinctions. For example,
`CONSULTATION DU POST-PARTUM PRÉCOCE` supports both MotherEarlyPP and NeonateEarlyPN;
`NOUVEAU-NÉ` additionally identifies the newborn. Absence of that subtitle never
means “mother.” The printed delivery-history section inside MotherHistory is
excluded from matching the Delivery form heading.

The shared JSON lexicon and thresholds are in
`app/src/main/assets/models/form_title_fusion.json`. Reliable compatible title
evidence adjusts bounded classifier scores. Multiple lines or repeated reads of
one heading are correlated evidence and do not multiply votes. Strong compatible
subtitle evidence may narrow a partial heading. Conflicting headings preserve the
classifier choice and request review. Missing/unreadable/low-confidence headings
also preserve its best choice and request review; no scan is rejected.
Partial headings that leave more than one form possible also request review,
even when the whole-image classifier has a strong preference. A weak title that
disagrees without changing the selected form is explicitly reported as disagreement.

`classifyWithEvidence()` returns the chosen form plus review/confidence metadata.
ScanService carries classification uncertainty as a scan-level review notice.
It preserves field confidence independently instead of flagging every field for
the same form-type ambiguity. The combined score is a review heuristic, not a
calibrated probability. The existing
service sequence, database schema, French display titles, and model-by-model
memory lifecycle remain in place.

## Training and evaluation

`prepare_form_title_training.py` derives title boxes from the organizer's PDF text
spans and transforms them with the generated source/camera homographies. It creates
original, perspective/lighting/rotation, zoom, and body-only negative images. Every
descendant stays in its original source-instance split. The eight underlying form
templates are shared across splits; this is not unseen-template validation.

The dataset has 4,056 training images and 816 images in each validation/test split,
from 1,792 source instances. It reads only the existing generated organizer forms.
Drive testdata and its transcriptions are forbidden as training inputs.

`train_form_title_detector.py` runs a gated 8-epoch pilot followed by up to 100 long
training epochs with early stopping, independent evaluation, and ONNX export. Its
outputs and state are under `ai/runs/form-title-evidence/training/`. No public
publication is automatic. Final acceptance also checks fixed deployment thresholds
and the complete title/OCR/fusion pipeline, rather than relying only on mAP.

The Python counterparts are `form_title_classifier.py` and
`form_title_evidence.py`. The native instrumentation captures classifier scores,
title boxes, exact OCR crops/readings, accepted distinctions, final scores, and
review flags. It supports classification-only tests and complete pipeline tests.
Real-camera testdata is evaluated only after the implementation is frozen.

Logical title detector/config assets map to Drive `models/shared/detectors`;
the printed reader/config map to `models/shared/ocr/form_title_ocr`, with its
dictionary under `models/shared/ocr/dictionaries`. The existing model-free feature
packaging and OTA architecture are retained.

## Completed evaluation

The shared YOLO11n OBB detector completed all 100 long-training epochs. Its exported
ONNX graph is 10,992,570 bytes, SHA-256
`0717851374b54b6022712693af1db410bec54044c839515c779aa3464615d279`.
At the deployed 0.25 threshold, generated test detection precision was 99.48% and
recall was 99.61%. On 816 augmented test pages, classification improved from
639/816 to 769/816. No previously correct classification became wrong, and all
remaining mistakes requested review. These splits share the eight base templates.

On the connected S200 Plus, the complete pipeline selected all eight real camera
forms correctly and took 4.80–24.35 seconds. Across four right-angle orientations,
combined selection was 32/32 versus 31/32 from the image classifier alone. Printed
title evidence corrected the Early PN mistake at 90 degrees. In the upright clean
pass, seven headings independently confirmed the exact type; MotherEarlyPP's role
subtitle was weaker, so its partial evidence retained the correct classifier
choice and requested review. The title step took approximately 0.6–1.7 seconds.

Written-field accuracy remained 144/179, with no field-value changes versus the
paired baseline. This evaluation contains one real photograph per form and does
not establish production-wide accuracy. Testdata was used only for diagnosis and
evaluation, including the generic thin-page-edge correction, never for training.

The measured report, per-form OCR input crops, raw native results, and cleanup
verification are under `ai/runs/form-title-evidence/camera_v2/`. Generated holdout
results are in `edge_val/` and `edge_test/` in the parent run directory. The native
test used a private OTA store; saved records/images were unchanged. Initial qualification left the installed 1.11.1 channel unchanged; the verified
implementation is included in release 1.12.0 with the Day1 branding update.
