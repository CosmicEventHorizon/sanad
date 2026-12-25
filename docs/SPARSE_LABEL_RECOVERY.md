# Outline evidence and sparse label recovery — 1.11.1

The shared two-class YOLO now runs for every configured form, independently of
page-registration success. Its classes remain checkbox outlines and table-cell
outlines; checkbox state is evaluated separately.

Full label homography and reference-image registration remain the preferred paths.
If both fail, visible label classes are paired with their stored canonical
positions. A robust similarity fit uses agreement between label pairs and refines
the consensus with weighted least squares. Misplaced detections can be excluded.
Existing detected boxes follow the exact image transform instead of being lost
when a repeated detector pass misses a label.

Two or more consistent labels provide translation, rotation and scale. A single
label can supply a conservative local estimate from its position, size and angle.
Missing-label positions are then inferred from the transformed stored layout.
The bounded canvas preserves the visible source image, including clipped borders.

A similarity estimate does not fully resolve perspective or curved paper.
Sparse-layout confidence is limited to 0.55 and a one-label fit to 0.20. Uncertain
registration caps final field confidence even when OCR itself is confident.
Fixed printed row numbers remain structural metadata rather than OCR estimates.

If no usable registration can be obtained, observed outlines still contribute:

- A checkbox or cell beside a visible label can refine that label-relative region
  directly in the photo's coordinate system.
- Association checks outline class, size and relative position. Unrelated squares,
  enclosing tables and cells containing the printed label are excluded.
- Observed checkbox regions keep checkbox marks out of handwriting assignment.
- Unassigned squares cannot erase handwriting evidence without a checkbox-field
  association.
- With no usable labels or registration, outlines remain observable but do not
  acquire invented field identities. Missing values remain empty for review.

There are no OCR-model, Room-schema, host-API, permission or resource changes.
This is an OTA feature-code update for the existing installed host.

## Validation scope

Tests cover missing-label recovery, scale/rotation/translation, a displaced
high-confidence label, one-label uncertainty, no-label behavior, and outline
association while registration fails. Fault injection changes only private
evaluation assets: a blank registration reference and detector output masks that
retain zero or two labels. Public model files and training data are unchanged.

On the phone, the no-label case still ran the outline model and returned 360
outlines, without fabricating label identities. With two retained label classes,
the sparse path inferred 48 additional label positions and still returned 360
outlines. These are estimated positions requiring review, not 48 newly detected
labels or proof that every inferred field is correct.

All eight original Drive camera photos were rerun separately on the phone with
the ordinary models. Every field value matched 1.11.0. Processing took
4.160–19.427 seconds per form, including diagnostic crop I/O. The no-label fault
case took 4.927 seconds and the two-label case 20.076 seconds. The latter's
nonfixed field confidence never exceeded its 0.35 registration estimate.

The final desktop replay also retained all values with unchanged sources during
execution. Tests passed: 73 Python, 88 Android app JVM and six OTA-builder tests.
The release's exact feature/model hashes match the final validated phone candidate.
There are two original JPEG fixtures and six lossless Android-equivalent decoded
fixtures; the latter timings exclude original JPEG decoding.

These eight ordinary photos already registered successfully; this change does not
fix their remaining handwriting-recognition errors. Aggregate measurements are in
`ota/SPARSE_LABEL_VALIDATION.json`. Raw evaluation images/transcriptions stay
outside the public release and are never used for training.
