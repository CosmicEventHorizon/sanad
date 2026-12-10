#!/usr/bin/env python3
"""Export all 13 source layouts as blank A4 PDFs and 300 DPI page images.

Synthetic pages retain their source vector artwork. Original booklet photos
use separately reviewed imagegen restorations; no photo is silently substituted
with a synthetic layout. Rendering at 300 DPI does not add source detail.
"""
import argparse
from pathlib import Path
import re
import zipfile
import fitz

ROOT = Path(__file__).resolve().parents[2]
PHOTO_NAMES = (
    "01-cover", "02-identification-and-medical-history", "03-obstetric-history",
    "04-current-pregnancy-left", "05-current-pregnancy-right",
)
SYNTHETIC_NAMES = (
    "01-pregnancy-postpartum-monitoring", "02-identification-and-history",
    "03-current-pregnancy", "04-labor-and-delivery", "05-early-postpartum-mother",
    "06-early-postnatal-newborn", "07-late-postpartum-mother", "08-late-postnatal-newborn",
)
PINK = (.97, .74, .8)
A4 = (595.2756, 841.8898)


def save_pdf(document, target):
    temporary = target.with_suffix(".tmp.pdf")
    document.save(temporary, garbage=4, deflate=True)
    temporary.replace(target)


def clear_specimen(document, index):
    document.select([index])
    page = document[0]
    footer = next(t for t in page.get_text().splitlines() if t.startswith("Document synthétique"))
    stream = page.read_contents().decode("latin1")
    stream = re.sub(r"BT\b.*?\bET", lambda m: "" if "/F3" in m[0] else m[0], stream, flags=re.S)
    lines = []
    blue = False
    for line in stream.splitlines():
        if line.endswith(" RG"):
            color = list(map(float, line.split()[:3]))
            blue = color[2] > color[0] + .2
        if blue and line.startswith("n ") and line.endswith(" S"):
            continue
        lines.append(line)
    contents = page.get_contents()
    document.update_stream(contents[0], "\n".join(lines).encode("latin1"))
    for extra in contents[1:]:
        document.update_stream(extra, b"")
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                characters = span["chars"]
                text = "".join(c["c"] for c in characters)
                for prefix in ("MÈRE — ", "Patiente fictive n°"):
                    if text.startswith(prefix) and len(characters) > len(prefix):
                        tail = characters[len(prefix):]
                        box = fitz.Rect(tail[0]["bbox"])
                        for character in tail[1:]:
                            box |= fitz.Rect(character["bbox"])
                        page.add_redact_annot(box, fill=PINK)
    page.apply_redactions(images=0, graphics=0, text=0)
    spans = [s for b in page.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
    assert all(s["font"].startswith("Helvetica") for s in spans)
    assert footer in page.get_text()
    assert not any(d.get("color") and d["color"][2] > d["color"][0] + .2 for d in page.get_drawings())


def export_page(document, folder, name, combined, group):
    save_pdf(document, folder / f"{name}.pdf")
    # PDF rendering provides a print-sized export without changing its artwork.
    document[0].get_pixmap(dpi=300, alpha=False).save(folder / f"{name}-300dpi.png")
    combined.insert_pdf(document)
    group.insert_pdf(document)
    print(f"{folder.name}/{name}: A4 PDF + 300 DPI PNG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", type=Path, required=True)
    args = parser.parse_args()
    output = ROOT / "forms"
    originals = output / "original-booklet"
    synthetic = output / "synthetic-specimens"
    originals.mkdir(parents=True, exist_ok=True)
    synthetic.mkdir(parents=True, exist_ok=True)
    combined = fitz.open()
    original_group = fitz.open()
    synthetic_group = fitz.open()
    for name in PHOTO_NAMES:
        image = originals / "restored-scans" / f"{name}.png"
        if not image.is_file():
            raise FileNotFoundError(image)
        document = fitz.open()
        page = document.new_page(width=A4[0], height=A4[1])
        page.insert_image(page.rect, filename=str(image), keep_proportion=True)
        export_page(document, originals, name, combined, original_group)
        document.close()
    with zipfile.ZipFile(args.source_zip) as archive:
        source = archive.read("data/Paper Registry/dossiers_specimen_10_patientes.pdf")
    for index, name in enumerate(SYNTHETIC_NAMES):
        document = fitz.open(stream=source, filetype="pdf")
        clear_specimen(document, index)
        export_page(document, synthetic, name, combined, synthetic_group)
        document.close()
    save_pdf(original_group, originals / "all-original-booklet-pages.pdf")
    save_pdf(synthetic_group, synthetic / "all-synthetic-specimens.pdf")
    save_pdf(combined, output / "all-blank-forms.pdf")
    assert len(combined) == 13
    assert len(original_group) == 5 and len(synthetic_group) == 8
    # Remove only the old generated root-level specimen copies now grouped above.
    for name in SYNTHETIC_NAMES:
        old = output / f"{name}.pdf"
        if old.exists():
            old.unlink()
    proof = ROOT / "ai/runs/original_archive_audit"
    proof.mkdir(parents=True, exist_ok=True)
    from PIL import Image, ImageDraw
    sheet = Image.new("RGB", (1800, 1200), "#dddddd")
    for index, page in enumerate(combined):
        pix = page.get_pixmap(matrix=fitz.Matrix(.5, .5), alpha=False)
        preview = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        preview.thumbnail((215, 325))
        if index < 5:
            x, y = index * 350, 20
            label = f"Original photo {index + 1}"
        else:
            x, y = (index - 5) % 8 * 225, 430
            label = f"Synthetic layout {index - 4}"
        sheet.paste(preview, (x + 5, y + 25))
        ImageDraw.Draw(sheet).text((x + 5, y + 5), label, fill="black")
    sheet.save(proof / "printable-layouts-proof.jpg")
    combined.close()
    original_group.close()
    synthetic_group.close()


if __name__ == "__main__":
    main()
