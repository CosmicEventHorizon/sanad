# Field review and validation

Drive feature 1.10.0 (sequence 10) leaves schema 4, host API 1 and model weights unchanged.

Every schema field is present in review even when a scan omits it. Structural row
numbers/anomaly types stay in row headings; MotherHistory CIN uses the patient
identity section. Nine Pregnancy visits each have 31 editable cells. Capture
limitations remain documented in UnsupportedCapture.kt; no results are invented.

All 207 unique field labels have English/French presentation names and explicit
units. Labels sit above input borders and wrap; saved records use stacked labels
and values. Technical keys remain unchanged in Room and model metadata.

Numeric/date/Boolean/enum grammar is shared by OCR, review edits, saved views and
typed saves. Wrong glyphs (for example 2Z0), invalid calendar dates, fractional
counts and incompatible units lower confidence and require correction before a
typed save. Existing number/date specialists retry malformed fast OCR. A fallback
cannot replace a valid candidate with malformed output. No digit substitution or
normal-looking answer is inferred.

Every numeric field has broad sanity and narrower transcription review ranges.
Outside either range, confidence is capped at 0.3 and the original value remains.
Edits cannot remove the flag while still outside range. Saved records recompute
the same warnings. Outliers are saveable after human review; they are never
clamped, deleted, or repeatedly reread just to produce a normal-looking value.
Systolic <= diastolic and parity > gravidity flag both related fields.

These configurable bands are transcription heuristics, not normal clinical
intervals or diagnostic thresholds. They intentionally do not flag every
clinically abnormal value. Values inside a band still require clinical judgment.
A 270 platelet count cannot be silently scaled: the schema unit is /µL. Explicit
270 ×10^9/L converts to 270000 /µL; bare 270 stays 270 and is flagged.

`schema/field_review.json` records labels, units, range policy and reference links.
`tools/update_field_review.py` updates all template/grammar/anchor bundles and
generates FieldRuleCatalog.kt from the same rules. It does not change detector
channels, crop positions or the relational schema. Regenerate this catalog after
future grammar edits.

References informing the broad review bands and platelet-unit handling:

- https://www.nhlbi.nih.gov/health/platelet-disorders/diagnosis
- https://www.nice.org.uk/guidance/ng201/chapter/Recommendations
- https://www.nice.org.uk/guidance/ng229/chapter/Recommendations
- https://www.who.int/publications/i/item/9789240045989
