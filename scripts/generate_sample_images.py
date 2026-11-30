"""Regenerate the sample images in samples/docs/images (PNG, JPEG, WebP, SVG).

Usage:  python scripts/generate_sample_images.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "samples" / "docs" / "images"


def logo() -> None:
    img = Image.new("RGBA", (480, 140), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, 136, 136), radius=24, fill=(31, 58, 95, 255))
    for i, colour in enumerate([(94, 234, 212), (255, 255, 255), (94, 234, 212)]):
        d.rectangle((30, 34 + i * 26, 110 - i * 18, 48 + i * 26), fill=colour)
    d.polygon([(160, 30), (460, 30), (430, 110), (160, 110)], fill=(15, 118, 110, 230))
    d.text((180, 55), "mdbookpdf", fill=(255, 255, 255, 255), font_size=30)
    img.save(OUT / "logo.png", optimize=True)


def photo() -> None:
    w, h = 1600, 1000
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(0, w):
            px[x, y] = (int(30 + 120 * y / h), int(80 + 100 * x / w), int(160 + 60 * math.sin(x / 140)))
    d = ImageDraw.Draw(img)
    for i in range(12):
        r = 40 + i * 12
        cx, cy = 200 + i * 110, 500 + int(200 * math.sin(i))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 255, 255), width=4)
    img.save(OUT / "photo.jpg", quality=82, optimize=True)


def chart() -> None:
    img = Image.new("RGB", (900, 500), "white")
    d = ImageDraw.Draw(img)
    d.line((60, 440, 860, 440), fill="black", width=2)
    d.line((60, 40, 60, 440), fill="black", width=2)
    values = [120, 260, 180, 340, 300, 390]
    for i, v in enumerate(values):
        x = 100 + i * 125
        d.rectangle((x, 440 - v, x + 80, 440), fill=(15, 118, 110))
        d.text((x + 20, 450), f"Q{i + 1}", fill="black", font_size=20)
    d.text((300, 10), "Deployments per quarter (WebP)", fill="black", font_size=24)
    img.save(OUT / "chart.webp", quality=85)


def panorama() -> None:
    w, h = 5000, 700
    img = Image.new("RGB", (w, h), (240, 244, 248))
    d = ImageDraw.Draw(img)
    for i in range(0, w, 250):
        height = 200 + int(250 * abs(math.sin(i / 700)))
        d.rectangle((i + 20, h - height, i + 200, h), fill=(31, 58, 95))
        d.rectangle((i + 60, h - height + 30, i + 160, h - height + 60), fill=(94, 234, 212))
    d.text((40, 30), "Panorama 5000x700 px: downscaled and fitted to the page width", fill="black", font_size=48)
    img.save(OUT / "panorama.png", optimize=True)


SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="220" viewBox="0 0 640 220">
  <rect x="0" y="0" width="640" height="220" rx="12" fill="#f1f5f9"/>
  <g font-family="Noto Sans, DejaVu Sans, Arial, sans-serif" font-size="18" text-anchor="middle">
    <rect x="30" y="80" width="150" height="60" rx="8" fill="#1f3a5f"/>
    <text x="105" y="116" fill="#fff">Markdown</text>
    <rect x="245" y="80" width="150" height="60" rx="8" fill="#0f766e"/>
    <text x="320" y="116" fill="#fff">HTML + CSS</text>
    <rect x="460" y="80" width="150" height="60" rx="8" fill="#b45309"/>
    <text x="535" y="116" fill="#fff">PDF</text>
    <path d="M180 110 H240 M395 110 H455" stroke="#334155" stroke-width="3" marker-end="url(#a)"/>
    <text x="320" y="40" fill="#334155" font-size="20">SVG stays vector in the PDF</text>
  </g>
  <defs><marker id="a" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto">
    <path d="M0,0 L10,5 L0,10 z" fill="#334155"/></marker></defs>
</svg>
"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    logo()
    photo()
    chart()
    panorama()
    (OUT / "diagram.svg").write_text(SVG, encoding="utf-8")
    print(f"Images written to {OUT}")


if __name__ == "__main__":
    main()
