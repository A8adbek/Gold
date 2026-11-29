"""A4 layout with fixed physical dimensions and no image resampling."""
import argparse
from pathlib import Path

BOX_W, BOX_H, GAP = 175, 90, 4
MM = 72 / 25.4


def make_pdf(output, images=(), mode="contain", slot=1):
    from PIL import Image, ImageOps
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    if len(images) > 3 or mode not in {"contain", "stretch"}:
        raise ValueError("1–3 ta rasm va contain yoki stretch rejimi kerak.")
    if not 1 <= slot <= 4 - (len(images) or 3):
        raise ValueError("Rasmlar tanlangan joydan boshlab A4 varaqqa sig‘maydi.")
    doc = Canvas(str(output) if isinstance(output, (str, Path)) else output, pagesize=(210 * MM, 297 * MM))
    count = len(images) or 3
    x = (210 - BOX_W) / 2
    top_margin = (297 - 3 * BOX_H - 2 * GAP) / 2
    for index in range(count):
        y = 297 - top_margin - BOX_H - (slot - 1 + index) * (BOX_H + GAP)
        if not images:
            doc.setLineWidth(0.5)
            doc.rect(x * MM, y * MM, BOX_W * MM, BOX_H * MM)
            doc.drawString((x + 5) * MM, (y + 82) * MM, "Chocolate Print Agent - 175 x 90 mm")
            continue
        with Image.open(images[index]) as source:
            frame = ImageOps.exif_transpose(source)
            if frame.mode not in {"RGB", "RGBA", "L", "CMYK"}:
                frame = frame.convert("RGBA")
            w, h = BOX_W, BOX_H
            if mode == "contain":
                ratio = min(w / frame.width, h / frame.height)
                w, h = frame.width * ratio, frame.height * ratio
            dx, dy = (BOX_W - w) / 2, (BOX_H - h) / 2
            # The white backing defines the full trim size in both modes.
            doc.setFillColorRGB(1, 1, 1)
            doc.rect(x * MM, y * MM, BOX_W * MM, BOX_H * MM, stroke=0, fill=1)
            doc.drawImage(ImageReader(frame), (x + dx) * MM, (y + dy) * MM,
                          w * MM, h * MM, mask="auto")
    doc.showPage()
    doc.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("images", nargs="*", type=Path)
    parser.add_argument("--mode", choices=("contain", "stretch"), default="contain")
    parser.add_argument("--slot", type=int, choices=(1, 2, 3), default=1)
    args = parser.parse_args()
    make_pdf(args.output, args.images, args.mode, args.slot)
