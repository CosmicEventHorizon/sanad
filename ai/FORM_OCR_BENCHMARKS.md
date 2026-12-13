# Per-form OCR routing and benchmarks

Measured on the Arch desktop CPU, with two ONNX inference threads. These are full pipeline measurements, including standardization, detection, OCR, parsing and automatic form classification, on one organizer/generated development page per form. They are not physical-phone timings or a production qualification.

| Form | Latin seconds | Latin filled text | Arabic seconds | Arabic filled text |
|---|---:|---:|---:|---:|
| 1 — pregnancy_monitoring | 7.09 | 2/4 | 3.10 | 3/4 |
| 2 — identification_and_history | 2.06 | 26/27 | 6.09 | 58/61 |
| 3 — current_pregnancy | 8.20 | 116/119 | 14.01 | 92/115 |
| 4 — labor_and_delivery | 7.42 | 5/6 | 1.86 | 4/4 |
| 5 — early_postpartum_mother | 6.29 | 7/7 | 3.29 | 10/11 |
| 6 — early_postnatal_newborn | 2.88 | 11/12 | 1.73 | 12/13 |
| 7 — late_postpartum_mother | 5.50 | 6/6 | 3.11 | 8/9 |
| 8 — late_postnatal_newborn | 1.70 | 11/12 | 1.66 | 13/13 |

Latin: 466/476 scored fields (97.9%); 184/193 nonempty text fields (95.3%). Empty fields and checkboxes are included in the first number.

Arabic: 467/499 scored fields (93.6%); 200/230 nonempty text fields (87.0%). Empty fields and checkboxes are included in the first number.

## Configuration

Edit `app/src/main/java/com/sanad/app/infrastructure/ocr/FormOcrConfig.kt`:

- `FORM_1` through `FORM_8` select the Latin/number/date profile. Forms 2, 3, 6 and 8 use the fine-tuned Latin PP-OCRv5 mobile CTC reader; forms 1, 4, 5 and 7 keep the source specialists for Latin.
- `ARABIC_FORM_1` through `ARABIC_FORM_8` select the original, handwriting-adapted or mixed word/number Arabic mobile reader. These choices use development comparisons, not a sealed test.
- `ARABIC_FAST_NUMERIC_FORMS` selects Arabic compact number/date handling. Form 1 retains its original long-identifier specialist.
- Invalid number/date results are retried together with the original specialist, once per reader stage. Accepted unit-review cases do not cause needless model reloads.
- A page-level Arabic script majority helps route very short Arabic words. A compact Arabic result containing only Latin characters cannot override a readable Latin result.
- Blank/space-only CTC outputs have zero confidence. Arabic glyph ordering preserves Unicode numbers and accented Latin runs.
- Sessions for the previous engine/model are closed before the next reader loads. No model-import or manual-language controls were added.

## Arabic adaptation and limits

The [official Arabic PP-OCRv5 mobile model](https://huggingface.co/PaddlePaddle/arabic_PP-OCRv5_mobile_rec) is exported to ONNX at approximately 8 MB. The first font-held-out pilot regressed and was rejected. A conservative adaptation then used separate source-page/text groups, fixed batch-normalization statistics, 6,000 training examples and 512 validation examples, followed by a short Arabic number/date adaptation. The eight benchmark pages were excluded. All available synthetic font styles are represented in training; these results must not be described as unseen-font evaluation.

On the same held-out validation crops, the final adapted model improves exact words from 44.7% to 53.3% and exact numbers/dates from 27.3% to 44.5%. These deliberately mixed, augmented validation crops are harder than the selected full-page examples. Arabic form 3 remains the weakest page: its text accuracy is not yet production grade.

No physical phone is connected. Under 40 seconds per form on a regular phone, peak phone memory and actual camera-photo robustness remain unverified. The existing emulator crashes with a host KVM error; no OS/virtualization settings were changed.

## Reproduce

Desktop pipeline:

```sh
python ai/scripts/run_on_arch.py .venv-paddle/bin/python ai/scripts/evaluate_dayone_port.py --configured-ocr --output ai/runs/form_ocr_routing/recheck_latin
python ai/scripts/run_on_arch.py .venv-paddle/bin/python ai/scripts/evaluate_dayone_port.py --configured-ocr --cohort synthetic_arabic --output ai/runs/form_ocr_routing/recheck_arabic
```

Native Android tests are compiled into `app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk`. With an authorized device, install the application and test APKs, then run:

```sh
python ai/scripts/run_on_arch.py python ai/scripts/run_phone_dayone_validation.py --serial DEVICE_SERIAL --cohort both --output ai/runs/form_ocr_routing/phone
```

The native test exercises all eight forms in both scripts, records field comparisons, per-form elapsed time, and whether each page meets 40 seconds. The host runner samples process memory and records whether the target is an emulator.

Application APK: `app/build/outputs/apk/debug/app-debug.apk`. All compact readers and source specialists are packaged offline. Android packaging is forced to run nonincrementally because the finalizer expands the APK beyond the incremental ZIP updater’s signed-integer limit.
