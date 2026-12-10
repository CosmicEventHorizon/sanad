#!/usr/bin/env python3
"""Extract eight distinct blank vector forms from the organizer source PDF.

Remove answer ink and synthetic specimen markings directly from PDF objects.
No image generation, photograph reconstruction or raster exports are used.
"""
import argparse
from pathlib import Path
import re
import shutil
import zipfile
import fitz

ROOT = Path(__file__).resolve().parents[2]
NAMES = (
    "01-pregnancy-postpartum-monitoring", "02-identification-and-history",
    "03-current-pregnancy", "04-labor-and-delivery", "05-early-postpartum-mother",
    "06-early-postnatal-newborn", "07-late-postpartum-mother", "08-late-postnatal-newborn",
)
PINK = (.97, .74, .8)


def save_pdf(document, target):
    temporary = target.with_suffix(".tmp.pdf")
    document.save(temporary, garbage=4, deflate=True)
    temporary.replace(target)


def clear_specimen(document, index):
    document.select([index])
    page = document[0]
    stream = page.read_contents().decode("latin1")
    source_only_markers = (
        r"SP\311CIMEN", r"DONN\311ES FICTIVES", "Patiente fictive",
        r"Mod\350le de formulaire neutre", r"Document synth\351tique",
    )
    # Remove complete text objects, avoiding positional redactions that would
    # also erase the title where the source's specimen badge overlaps it.
    stream = re.sub(
        r"BT\b.*?\bET",
        lambda m: "" if "/F3" in m[0] or any(t in m[0] for t in source_only_markers) else m[0],
        stream, flags=re.S,
    )
    lines = []
    blue = False
    for line in stream.splitlines():
        if re.fullmatch(r"n [-\d.]+ [-\d.]+ 160 26 re S", line):
            continue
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
                if any(marker in text.casefold() for marker in (
                    "document synthétique", "spécimen", "patiente fictive",
                )):
                    box = fitz.Rect(span["bbox"])
                    if "SPÉCIMEN" in text:
                        # Clear the specimen badge's enclosing border as well.
                        for drawing in page.get_drawings():
                            border = drawing["rect"]
                            if border.y1 < 80 and border.contains(box.tl) and border.contains(box.br):
                                box |= border
                    box += (-1, -1, 1, 1)
                    page.add_redact_annot(box, fill=PINK)
                    continue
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
    assert not any(marker in page.get_text().casefold() for marker in (
        "document synthétique", "spécimen", "patiente fictive", "données fictives",
    ))
    assert not any(d.get("color") and d["color"][2] > d["color"][0] + .2 for d in page.get_drawings())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", type=Path, required=True)
    args = parser.parse_args()
    output = ROOT / "forms"
    output.mkdir(exist_ok=True)
    with zipfile.ZipFile(args.source_zip) as archive:
        source = archive.read("data/Paper Registry/dossiers_specimen_10_patientes.pdf")
    with fitz.open(stream=source, filetype="pdf") as original:
        assert len(original) == 80
        # All ten patient records repeat the same eight printed form headings.
        for index in range(8):
            heading = original[index].get_text().splitlines()[0]
            assert all(original[j].get_text().splitlines()[0] == heading
                       for j in range(index, 80, 8))
    for index, name in enumerate(NAMES):
        with fitz.open(stream=source, filetype="pdf") as document:
            clear_specimen(document, index)
            assert len(document) == 1
            assert not document[0].get_images()
            save_pdf(document, output / f"{name}.pdf")
        print(f"{name}.pdf: one blank vector form from source page {index + 1}")
    # Remove only obsolete exports created by earlier versions of this script.
    for folder in ("original-booklet", "synthetic-specimens"):
        legacy = output / folder
        if legacy.exists():
            shutil.rmtree(legacy)
    for name in ("all-blank-forms.pdf", "all-blank-original-pages.pdf",
                 "README.md", "restoration-provenance.json"):
        legacy = output / name
        if legacy.exists():
            legacy.unlink()
    assert sorted(p.name for p in output.iterdir()) == sorted(f"{n}.pdf" for n in NAMES)


if __name__ == "__main__":
    main()
