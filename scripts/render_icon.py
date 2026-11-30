"""Render the KirOS family icon (dark + light) in the readme-header-v1 style.

Square brand-colour frame, monochrome 3D wireframe inside (a twisting square
tunnel: a terminal window recursing into the core), two overlapping letters
K (white, brand outline) and O (brand fill, white outline).
"""

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BRAND = (0x4F, 0xE0, 0x8E)  # KirOS green #4fe08e
S = 2048  # supersampled canvas
FONT = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
SIZES = [16, 24, 32, 48, 64, 96, 128, 180, 192, 256, 384, 512, 1024]


def tunnel(draw, box, light):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2 + 60, (y0 + y1) / 2 - 40
    half = (x1 - x0) * 0.78
    rings = 34
    pts_per_side = 14
    prev = None
    for i in range(rings):
        t = i / (rings - 1)
        scale = half * (0.93 ** (i * 1.55))
        rot = math.radians(i * 4.2)
        # shade: far rings fade
        v = int(235 - 175 * t) if not light else int(70 + 140 * t)
        col = (v, v, v)
        w = max(2, int(9 * (1 - t) + 2))
        ring = []
        corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        for k in range(4):
            ax, ay = corners[k]
            bx, by = corners[(k + 1) % 4]
            for j in range(pts_per_side):
                u = j / pts_per_side
                px, py = ax + (bx - ax) * u, ay + (by - ay) * u
                rx = px * math.cos(rot) - py * math.sin(rot)
                ry = px * math.sin(rot) + py * math.cos(rot)
                ring.append((cx + rx * scale, cy + ry * scale))
        draw.line(ring + [ring[0]], fill=col, width=w, joint="curve")
        if prev is not None:
            for j in range(0, len(ring), 2):
                draw.line([prev[j], ring[j]], fill=col, width=max(2, w - 2))
        prev = ring


def letter(base, text, size, pos, fill, stroke, stroke_w, shadow):
    font = ImageFont.truetype(FONT, size)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if shadow:
        sh = Image.new("RGBA", base.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text(
            (pos[0] + 22, pos[1] + 26),
            text,
            font=font,
            fill=(0, 0, 0, 170),
            stroke_width=stroke_w,
            stroke_fill=(0, 0, 0, 170),
        )
        base.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
    d.text(pos, text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke)
    base.alpha_composite(layer)


def render(light):
    bg = (255, 255, 255, 255) if light else (0, 0, 0, 255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    m = 216  # outer margin
    fw = 72  # frame width
    frame = (m, m + 40, S - m, S - m - 40)
    inner = (frame[0] + fw, frame[1] + fw, frame[2] - fw, frame[3] - fw)
    d = ImageDraw.Draw(img)
    if not light:
        d.rectangle((0, 0, S, S), fill=bg)
    d.rectangle(frame, fill=BRAND + (255,))
    d.rectangle(inner, fill=(255, 255, 255, 255) if light else (8, 8, 8, 255))
    mesh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    tunnel(ImageDraw.Draw(mesh), inner, light)
    clip = Image.new("L", (S, S), 0)
    ImageDraw.Draw(clip).rectangle(inner, fill=255)
    img.paste(mesh, (0, 0), Image.composite(mesh, Image.new("RGBA", (S, S)), clip))
    white = (255, 255, 255, 255)
    brand = BRAND + (255,)
    letter(img, "K", 1000, (400, 400), white, brand, 34, shadow=True)
    letter(img, "O", 860, (900, 640), brand, white, 34, shadow=True)
    return img


def main(out):
    out = Path(out)
    for mode in ("dark", "light"):
        big = render(mode == "light")
        (out / mode).mkdir(parents=True, exist_ok=True)
        for size in SIZES:
            im = big.resize((size, size), Image.LANCZOS)
            im.save(out / mode / f"KirOS-{mode}-{size}.png", optimize=True)


if __name__ == "__main__":
    main(sys.argv[1])
