# Post-read parsing and final validation

Processing order: OCR probabilities → field syntax and plausible candidate selection → unit/date/text parsing → final value checks → review UI.

The CTC field decoder uses the current field's schema and the model's actual posterior probabilities. A reading can be replaced by a more plausible supported alternative even when that alternative has only 1% support. There is no minimum probability or relative score gate. Numeric values retain observed glyph slots, including adjacent equal replacement digits. Dates use full CTC sequence probabilities, accounting for blanks and repeated tokens, rather than a single peak frame per glyph. No fixed letter-to-digit substitution table or word dictionary generates replacement text.

Existing schema sanity ranges, calendar rules and unit conversions help rank actual model-supported alternatives. Among plausible candidates, model evidence guides selection. A normal-range review band alone does not rewrite a rare but physically possible reading; it is used only by final warnings. No value is clamped into range or replaced by a fixed guess. If no supported plausible alternative exists, the original outlier remains for review. Date recovery preserves supplied components and never fills an absent year. Low detector/OCR confidence never creates a field warning. Warnings describe malformed values, unrealistic measurements, contradictions, or incomplete populated dates. Wholly empty fields remain neutral. A realistic wrong reading can therefore remain unflagged.

Date recovery first tries the open sequence reading and recovery around strongly supported digit evidence, then considers the calendar-constrained alternatives without a probability floor. A repair that changes the number of digit strokes retains the existing independent date specialist retry, even if the fast correction now looks valid. This avoids skipping the specialist after an ambiguous separator repair. Retries remain limited to two crops and eight seconds across the scan; incomplete retries retain the fast reading. Specialist candidates also preserve supplied date components. Inference confidence can guide rereads, but never creates a UI field warning by itself.

## Parsing

| Input | Field | Display/storage value |
|---|---|---|
| `24/05` | Date | Day `24`, month `05`, year empty; only year marked missing |
| `24/05/2026` | Date | Separate components; ISO `2026-05-24` for storage |
| `24/05/26` | Date | Year `26` remains visible and requires four digits |
| `31/02/2026` | Date | Invalid day marked; no calendar correction |
| `2.6 kg` | Kilograms | `2.6` |
| `2.6 kg` | Grams | `2600` |
| `270 ×10^9/L` | Platelets per µL | `270000` |
| `110 / 70 mmHg` | Blood pressure | Systolic `110`, diastolic `70` |
| Repeated whitespace | Text | Single spaces, trimmed |
| `PAS DE FIÈVRE. HTA CONNUE` | Narrative | `Pas de fièvre. HTA connue` |
| `AMINA EL KADI` | Person name | `Amina el Kadi` |

Unicode digits are normalized. Medical abbreviations, identifiers, units, Arabic, and name casing have separate handling. Text cleanup does not perform spelling or medical correction. A string-only parser does not apply guessed OCR unit substitutions; those require model-supported character alternatives or explicit human correction.

All schema date fields use day/month/year inputs. Empty dates are optional. A partly populated date cannot be saved into a Room/Supabase DATE column until completed; no year is invented and no image write begins for a rejected date. Existing patient identities, database schema, saved records, and original scan images are preserved.

The original OCR reading is available through the review field's information button when parsing changed its display value. This is transient review metadata; the original scan images continue to be stored with the record.

## Validation

JVM tests cover low-probability numeric alternatives, repeated digits, date separators, preserved outliers, partial dates, calendar errors, unit conversion, text normalization, editing, and save behavior. Native tests load the actual downloaded feature through the installed host, exercise separate date inputs, check component error states, and run the complete pipeline on eight fixed camera evaluation images. Evaluation images never train models or thresholds.

This change implements the requested decoding and review behavior; it does not claim production-grade OCR accuracy or that plausibility proves a reading is correct.

Historical release 1.13.0 validation: 123 JVM tests passed, four optional tests skipped; the supplied 611-field frozen-reading replay also passed separately. The downloaded feature's native UI test verified only the missing year is marked for `24/05`, and adding `2026` clears that error. Patient and saved-image inventories matched before and after tests.

| Fixed camera example | Full phone pipeline | Written values matched |
|---|---:|---:|
| RecordDetails | 6.45 s | 2/5 |
| MotherHistory | 17.47 s | 25/38 |
| Pregnancy | 19.89 s | 89/106 |
| Delivery | 5.78 s | 3/6 |
| MotherEarlyPP | 4.77 s | 1/1 |
| NeonateEarlyPN | 5.50 s | 4/4 |
| MotherLatePP | 7.16 s | 7/7 |
| NeonateLatePN | 6.43 s | 10/12 |

In 1.13.0 all eight classified correctly. Written-value matching was 141/179, versus 144/179 previously on these fixed evaluation images. Numeric alternatives can turn a normal/nonnumeric notation into a plausible but wrong number. Release 1.13.1 restores calendar-aware selection of actual alternatives and fixes repeated-digit date decoding. No model weights or thresholds were fitted to these examples.


## Release 1.13.1 validation

128 JVM tests passed; five optional tests were skipped. Native full-pipeline assertions verify `15/08/2025`, `12/11/2025`, and three further dates with fused day/month/year groups. Genuinely partial dates keep their missing components. Original patients and saved scan images were unchanged.

| Camera example | Full phone pipeline | Written values matched |
|---|---:|---:|
| Pregnancy | 29.58 s | 96/106 |
| MotherHistory | 20.04 s | 27/38 |
| RecordDetails | 6.31 s | 2/5 |
| Delivery | 5.66 s | 3/6 |
| NeonateLatePN | 6.62 s | 11/12 |
| NeonateEarlyPN | 5.20 s | 4/4 |
| MotherLatePP | 11.30 s | 7/7 |
| MotherEarlyPP | 4.80 s | 1/1 |

All eight classified correctly and finished under 30 seconds on this connected S200 Plus. Written values: **151/179**, compared with **141/179** in 1.13.0 and **144/179** in the earlier baseline. No detector or OCR weights changed. All changes are generic inference, parsing and retry rules; evaluation images never train models or thresholds. Plausible wrong readings remain possible and are not flagged merely for weak confidence.
