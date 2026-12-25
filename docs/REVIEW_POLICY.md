# Field review policy

## Current policy — 1.12.2

Field warnings depend only on the current value and related fields. OCR and
YOLO confidence never trigger a field warning, even for a zero confidence score.
Plausible text, numbers, dates, choices and checkbox values are left unflagged.
Empty, whitespace-only, missing and unsupported captures are neutral and editable.
An unchecked checkbox (`false`) and numeric zero are actual values and are checked
normally: for example, zero birth weight is out of range.

`FieldReviewPolicy.flaggedKeys()` delegates to `FormFieldValidation.issues()`.
Existing format/type/unit rules, valid-date checks, realistic ranges and cross-field
contradictions remain. Values are preserved, never silently clamped or replaced.
Complete date formats still matter because Room/Supabase DATE values require a
full date. Correctly transcribed unusual or incomplete values may need correction
or review even though their OCR transcription is accurate.

Warnings are recomputed from current values after every edit. Correcting one side
of a contradiction clears both sides when the pair is now plausible. Original
warning flags are not carried forward after the underlying issue is resolved.

Form classification and page alignment uncertainty remain scan-level notices.
They do not lower field scores or add individual field warnings. Confidence still
helps choose OCR readings internally, but does not control the warning UI. The
legacy DTO name `lowConfidenceKeys` now holds value-validation warnings only.
Saving remains an explicit human action; no field or record is automatically
marked human-verified because a value looks plausible.

## Validation

On 611 frozen native phone outputs, the production Kotlin policy produced 34
warnings, all attributable to existing value-validation rules. All 252 empty
fields and all 124 correctly read, format-valid written values were unflagged.
Compared with the previous 1.12.1 phone run, the 11 remaining confidence-only
warnings are removed (45 to 34). No OCR models, field values or ranges changed.

Plausibility cannot establish transcription accuracy: 22 of 35 wrong written
readings in this small cohort look valid and remain unflagged. Testdata was used
only for evaluation, not model training or threshold fitting. The camera cohort
contains one image per form and is not a production-wide accuracy guarantee.

JVM tests cover plausible values at zero/low/nonfinite OCR confidence, empty fields
across all forms, unchecked boxes, impossible dates, invalid numbers, out-of-range
measurements, and clearing both sides of a corrected contradiction. A private
native phone check loads the exact candidate feature and confirms that plausible
low-confidence values pass while impossible high-confidence values are flagged.

Release 1.12.2 is a code-only OTA patch for the existing 1.12.0 ARM64 host. Models,
Room schema, saved patients and scans remain unchanged. Measurements and release
verification are retained under `ai/runs/value-only-review/` and
`ai/runs/review-policy/plausibility_evaluation.json`.
