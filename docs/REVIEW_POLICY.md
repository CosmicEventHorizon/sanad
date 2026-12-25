# Field review policy

Empty or whitespace-only fields are neutral, including missed and unsupported
captures. They remain editable. An unchecked checkbox (`false`) and a numeric
zero are actual values and are checked normally.

`FieldReviewPolicy` owns the operating thresholds for the existing composite
scores: 0.35 for text/numbers/dates, 0.65 for checkboxes, and 0.60 for enums.
Text scores already multiply OCR and localization evidence, and a reliable
secondary reader is capped at 0.65 before multiplication. The previous 0.80
cutoff incorrectly treated these products as accuracy probabilities.

Invalid formats, units, dates, out-of-range values and cross-field contradictions
still require review at any confidence. Unusually high/low readings are preserved,
never silently clamped or replaced. A correctly transcribed unusual value may
therefore still receive a warning.

Form classification and page alignment uncertainty each produce one notice for
the scan. They no longer lower every field score. Manual corrections clear the
original confidence warning; any remaining validation problem stays flagged.
Saving remains an explicit human action. Unflagged fields are not automatically
marked as human-verified in Room or Supabase.

## Evaluation

The thresholds are an adjustment to the operating policy, not a newly trained
probability calibration model. They were chosen from the score construction and
reader caps, not fitted to Drive testdata. The camera cohort is evaluation only.

Replaying 611 frozen native phone readings through the actual Kotlin review
policy reduced warnings from 474 to 76. All 252 empty fields became neutral.
117 of 124 correctly read written fields with no validation issues were
unflagged (94.4%). Of all 144 correctly read written fields, 27 still required
review, including 20 with validation issues. Grammar, range and contradiction
checks retained all 34 existing validation warnings.

Scores cannot identify every wrong transcription: 13 of 35 nonempty written
errors were flagged in this replay; 22 were unflagged. Lower false-warning rates
do not improve OCR accuracy. The cohort has one photograph per form and is not
proof of production-wide error detection. No new OCR training was performed.

The replay conservatively retains the former global score caps from its frozen
inputs. A fresh native run also checks the current pipeline without those caps.
Local measurements and provenance are under `ai/runs/review-policy/`.

The fresh native run produced 45 warnings across the same 611 fields after
removing the global score caps. All 252 empty fields were neutral, all 34
validation warnings remained, and OCR values were identical. All eight forms
were classified correctly; full processing took 4.60–19.01 seconds on that run.
Patients and saved scan images were unchanged. Release 1.12.1 carries this as a
code-only OTA update for the existing 1.12.0 host, with no new models.
