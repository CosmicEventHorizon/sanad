# Printable blank forms

All 13 visually distinct views from the supplied organizer archive are included.
Use `all-blank-forms.pdf` to print everything, or choose one of the two folders:

- `original-booklet/`: five restored views of the photographed original pink booklet.
  `all-original-booklet-pages.pdf` prints those five pages only.
- `synthetic-specimens/`: eight blank layouts from the specimen PDF.
  `all-synthetic-specimens.pdf` prints those eight layouts only.

Each layout has an A4 PDF and a 300 DPI PNG (2481 × 3508 pixels). Print PDFs at
actual size / 100%, one page per sheet. The two original pregnancy-table photos
are overlapping halves of a wide table; they remain separate views.

Handwritten answers and pen ticks are cleared. The pink paper, printed labels,
checkbox outlines and tables are retained. The original booklet pages have no
synthetic-document footer. The synthetic specimens retain their source's printed
specimen banner and synthetic-document footer and are explicitly separated here.

## Source and fidelity

The source ZIP matches all 133 local organizer files byte for byte. It contains
80 synthetic PDF pages (eight layouts repeated for ten patients), matching PNGs,
and only five photos of the actual booklet. It contains no original photos of
labor/delivery or the mother/newborn postpartum pages.

The eight synthetic PDFs retain vector artwork from the source, so text and
lines remain sharp when printed. The five photographs were restored with the
built-in imagegen tool: handwriting, background, perspective, shadows and the
cover's paper strip were removed. Those restorations are **not pixel-identical
blank masters**; AI restoration can alter typography or small details. The
300 DPI exports provide print-sized files but do not recover detail missing
from the original 900 × 1600 photos. Use these for app/camera testing.

`original-booklet/restored-scans/` holds the reviewed restoration inputs.
`restoration-provenance.json` records sources, prompts and limitations.
Regenerate print exports using:

```
python ai/scripts/export_blank_forms.py --source-zip /path/to/dayone-participants.zip
```

The app and its model assets are unchanged.
