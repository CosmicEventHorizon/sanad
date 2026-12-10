#!/usr/bin/env python3
"""Build a concise Sanad hackathon demo deck from real pipeline artifacts."""

from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parents[2]
OUT = Path("/home/anon/Sanad-Demo-Presentation.pptx")
TMP = Path("/tmp/sanad_demo_deck")
CAMERA = ROOT / "ai/runs/standardized_pipeline/phone_camera_final/2026-11-17-08-19-25-850"
EVAL = ROOT / "ai/runs/standardized_pipeline/evaluation_corrected/01_000010__full"

NAVY = RGBColor(11, 24, 38)
NAVY_2 = RGBColor(18, 39, 57)
TEAL = RGBColor(27, 194, 176)
TEAL_DARK = RGBColor(9, 113, 110)
WHITE = RGBColor(246, 249, 251)
MUTED = RGBColor(168, 186, 199)
CORAL = RGBColor(255, 111, 97)
GOLD = RGBColor(244, 193, 83)


def set_bg(slide, color=NAVY):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def text(slide, value, x, y, w, h, size=24, color=WHITE, bold=False,
         align=PP_ALIGN.LEFT, font="Aptos", margin=0.02, valign=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Inches(margin)
    frame.margin_top = frame.margin_bottom = Inches(margin)
    frame.vertical_anchor = valign
    para = frame.paragraphs[0]
    para.text = value
    para.alignment = align
    for run in para.runs:
        run.font.name = font
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return box


def title(slide, value, kicker=None):
    if kicker:
        text(slide, kicker.upper(), 0.72, 0.45, 7.5, 0.3, 11, TEAL, True)
    text(slide, value, 0.7, 0.78 if kicker else 0.48, 12.0, 0.65, 28, WHITE, True)


def pill(slide, value, x, y, w, color=TEAL, text_color=NAVY):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(0.38))
    shape.fill.solid(); shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    text(slide, value, x, y + 0.01, w, 0.34, 11, text_color, True, PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)


def card(slide, x, y, w, h, fill=NAVY_2, line=None, radius=True):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid(); shape.fill.fore_color.rgb = fill
    if line:
        shape.line.color.rgb = line; shape.line.width = Pt(1.2)
    else:
        shape.line.fill.background()
    return shape


def add_footer(slide, number):
    text(slide, f"SANAD  •  OFFLINE FORM INTELLIGENCE                                      {number}",
         0.72, 7.15, 11.9, 0.18, 8, MUTED)


def image_fit(slide, path, x, y, w, h, border=WHITE):
    path = Path(path)
    with Image.open(path) as im:
        iw, ih = im.size
    target = w / h
    source = iw / ih
    if source > target:
        crop_w = int(ih * target)
        left = (iw - crop_w) // 2
        crop = (left, 0, left + crop_w, ih)
    else:
        crop_h = int(iw / target)
        top = (ih - crop_h) // 2
        crop = (0, top, iw, top + crop_h)
    TMP.mkdir(parents=True, exist_ok=True)
    target_path = TMP / f"{path.stem}_{int(x*10)}_{int(y*10)}.jpg"
    with Image.open(path) as im:
        im.convert("RGB").crop(crop).resize((int(w * 180), int(h * 180)), Image.Resampling.LANCZOS).save(target_path, quality=90)
    card(slide, x - 0.04, y - 0.04, w + 0.08, h + 0.08, NAVY_2, border)
    slide.shapes.add_picture(str(target_path), Inches(x), Inches(y), Inches(w), Inches(h))


def metric(slide, number, label, x, y, color=TEAL):
    text(slide, number, x, y, 2.6, 0.7, 34, color, True)
    text(slide, label, x, y + 0.63, 2.65, 0.65, 12, MUTED)


def main():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1 — title
    slide = prs.slides.add_slide(blank); set_bg(slide)
    card(slide, 8.45, -0.5, 5.5, 8.5, TEAL_DARK, radius=False)
    image_fit(slide, CAMERA / "05_crop_contact_sheet.png", 8.85, 0.62, 3.7, 6.25, WHITE)
    pill(slide, "HACKATHON DEMO", 0.78, 0.78, 1.72, TEAL)
    text(slide, "SANAD", 0.72, 1.55, 7.2, 1.0, 46, WHITE, True)
    text(slide, "Turn a phone photo into\nstructured health-form data.", 0.75, 2.56, 7.25, 1.55, 29, WHITE, True)
    text(slide, "Offline • Camera-ready • Form 1 • Latin handwriting", 0.78, 4.48, 6.9, 0.42, 16, MUTED)
    card(slide, 0.76, 5.38, 6.8, 1.05, NAVY_2, TEAL)
    text(slide, "Capture → standardize → detect → read → structure", 1.03, 5.68, 6.25, 0.36, 16, WHITE, True)
    add_footer(slide, 1)

    # 2 — problem
    slide = prs.slides.add_slide(blank); set_bg(slide)
    title(slide, "Paper forms are easy to fill—and hard to use.", "The problem")
    problems = [
        ("01", "Camera variability", "Perspective, rotation, shadows, zoom and missing borders."),
        ("02", "Mixed visual signals", "Printed labels, handwriting and checkboxes share one page."),
        ("03", "Production constraints", "Health workflows need fast, private, offline processing."),
    ]
    for i, (n, heading, body) in enumerate(problems):
        x = 0.72 + i * 4.18
        card(slide, x, 1.75, 3.78, 3.25, NAVY_2, TEAL if i == 0 else None)
        text(slide, n, x + 0.28, 2.05, 0.8, 0.55, 25, TEAL, True)
        text(slide, heading, x + 0.28, 2.78, 3.1, 0.5, 19, WHITE, True)
        text(slide, body, x + 0.28, 3.52, 3.12, 1.1, 14, MUTED)
    text(slide, "SANAD makes the input predictable before asking AI to interpret it.", 0.78, 5.72, 11.8, 0.6, 22, WHITE, True, PP_ALIGN.CENTER)
    add_footer(slide, 2)

    # 3 — pipeline
    slide = prs.slides.add_slide(blank); set_bg(slide)
    title(slide, "One deterministic pipeline—from pixels to fields.", "How it works")
    steps = [
        ("1", "CAPTURE", "Phone camera"),
        ("2", "STANDARDIZE", "Crop • rectify • light"),
        ("3", "LOCALIZE", "Labels • handwriting"),
        ("4", "READ", "OCR • checkboxes"),
        ("5", "RETURN", "Structured fields"),
    ]
    for i, (n, heading, body) in enumerate(steps):
        x = 0.53 + i * 2.54
        card(slide, x, 2.0, 2.18, 2.55, NAVY_2, TEAL if i in (1, 3) else None)
        pill(slide, n, x + 0.74, 2.28, 0.68, TEAL)
        text(slide, heading, x + 0.12, 3.02, 1.94, 0.34, 14, WHITE, True, PP_ALIGN.CENTER)
        text(slide, body, x + 0.15, 3.55, 1.88, 0.6, 11, MUTED, False, PP_ALIGN.CENTER)
        if i < 4:
            text(slide, "›", x + 2.2, 2.92, 0.34, 0.55, 28, TEAL, True, PP_ALIGN.CENTER)
    card(slide, 1.4, 5.22, 10.5, 0.86, TEAL_DARK)
    text(slide, "Same preprocessing in training and Android production = less domain shift.", 1.72, 5.48, 9.85, 0.32, 17, WHITE, True, PP_ALIGN.CENTER)
    add_footer(slide, 3)

    # 4 — real camera standardization
    slide = prs.slides.add_slide(blank); set_bg(slide)
    title(slide, "Camera photos become a stable canonical page.", "Real camera test")
    image_fit(slide, CAMERA / "00_input.png", 0.72, 1.52, 5.5, 4.65, WHITE)
    image_fit(slide, CAMERA / "01_anchor_detections.png", 7.1, 1.52, 5.5, 4.65, TEAL)
    pill(slide, "RAW PHONE PHOTO", 0.95, 1.73, 1.75, CORAL, WHITE)
    pill(slide, "RECTIFIED + ANCHORED", 7.34, 1.73, 2.22, TEAL)
    text(slide, "perspective • screen glare • rotation", 1.1, 6.32, 4.8, 0.3, 11, MUTED, False, PP_ALIGN.CENTER)
    text(slide, "9 / 10 anchors detected", 7.52, 6.27, 4.7, 0.36, 16, TEAL, True, PP_ALIGN.CENTER)
    add_footer(slide, 4)

    # 5 — models see crops
    slide = prs.slides.add_slide(blank); set_bg(slide)
    title(slide, "Models only see the crop relevant to each task.", "Field intelligence")
    image_fit(slide, EVAL / "05_crop_contact_sheet.png", 0.68, 1.47, 8.1, 5.25, WHITE)
    card(slide, 9.18, 1.52, 3.45, 1.28, NAVY_2, TEAL)
    text(slide, "HANDWRITING", 9.5, 1.8, 2.8, 0.28, 12, TEAL, True)
    text(slide, "PP‑OCRv6 reads assigned text crops", 9.5, 2.18, 2.75, 0.38, 14, WHITE, True)
    card(slide, 9.18, 3.02, 3.45, 1.28, NAVY_2, TEAL)
    text(slide, "CHECKBOXES", 9.5, 3.3, 2.8, 0.28, 12, TEAL, True)
    text(slide, "Tiny classifier scores each box", 9.5, 3.68, 2.75, 0.38, 14, WHITE, True)
    card(slide, 9.18, 4.52, 3.45, 1.28, NAVY_2, TEAL)
    text(slide, "OTHER", 9.5, 4.8, 2.8, 0.28, 12, TEAL, True)
    text(slide, "Handwriting presence overrides choices", 9.5, 5.18, 2.75, 0.46, 14, WHITE, True)
    add_footer(slide, 5)

    # 6 — results
    slide = prs.slides.add_slide(blank); set_bg(slide)
    title(slide, "Accepted by the full end-to-end test gate.", "Measured results")
    metric(slide, "96.8%", "exact fields\nfull-page test set", 0.82, 1.72, TEAL)
    metric(slide, "90.0%", "exact visible fields\npartial / zoomed pages", 3.75, 1.72, GOLD)
    metric(slide, "10 / 10", "mean anchors detected\non full pages", 6.72, 1.72, TEAL)
    metric(slide, "100%", "checkbox test accuracy\n626 held-out crops", 9.73, 1.72, GOLD)
    card(slide, 0.78, 4.06, 11.82, 1.68, NAVY_2, TEAL)
    text(slide, "Real camera photo", 1.14, 4.42, 2.6, 0.38, 15, TEAL, True)
    text(slide, "S1-00000", 3.32, 4.37, 1.6, 0.42, 19, WHITE, True)
    text(slide, "South", 5.05, 4.37, 1.2, 0.42, 19, WHITE, True)
    text(slide, "CSC • Fixed", 6.42, 4.37, 1.8, 0.42, 19, WHITE, True)
    text(slide, "High risk ✓", 8.37, 4.37, 1.65, 0.42, 19, WHITE, True)
    text(slide, "2 risk factors", 10.18, 4.37, 1.86, 0.42, 19, WHITE, True)
    text(slide, "Evaluation: 305 / 315 full-page fields and 36 / 40 visible partial-page fields exact.", 1.14, 5.06, 10.9, 0.3, 12, MUTED, False, PP_ALIGN.CENTER)
    add_footer(slide, 6)

    # 7 — demo script
    slide = prs.slides.add_slide(blank); set_bg(slide)
    title(slide, "Live demo: photo in, structured form out.", "Show, don't tell")
    demo = [
        ("1", "Capture", "Open Sanad and photograph Form 1."),
        ("2", "Process", "Point out rectification and on-device inference."),
        ("3", "Verify", "Show form number, region, facility and risk factors."),
        ("4", "Close", "No cloud required. The data stays on the device."),
    ]
    for i, (n, heading, body) in enumerate(demo):
        y = 1.56 + i * 1.13
        pill(slide, n, 0.86, y, 0.62, TEAL)
        text(slide, heading, 1.72, y - 0.01, 1.65, 0.38, 17, WHITE, True)
        text(slide, body, 3.38, y, 5.45, 0.42, 14, MUTED)
    card(slide, 9.12, 1.57, 3.48, 4.55, TEAL_DARK)
    text(slide, "THE TAKEAWAY", 9.47, 1.95, 2.75, 0.35, 12, WHITE, True, PP_ALIGN.CENTER)
    text(slide, "SANAD turns\nordinary camera photos\ninto usable health data—\nprivately and offline.", 9.47, 2.62, 2.75, 2.3, 22, WHITE, True, PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    pill(slide, "READY FOR PILOT", 9.72, 5.38, 2.25, GOLD, NAVY)
    text(slide, "Tip: keep most of the form visible for the cleanest live result.", 0.88, 6.48, 7.8, 0.34, 12, GOLD, True)
    add_footer(slide, 7)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
