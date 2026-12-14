#!/usr/bin/env python3
"""Generate a practice hurricane map like the manual's Task 2.3 example.

Satellite-style ocean image, 1° lat/long graticule with printed labels, and a
spiral hurricane whose eye sits at a known coordinate. Use it to drill the Eye
tab; ground truth is printed and encoded in the filename.

Run:  python3 make_sample_map.py [lat_deg lon_deg]   e.g. 18.4667 -153.1833
Needs Pillow (dev machine only).
"""
import math
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import numpy as np

PX_PER_DEG = 200
TOP_LAT, LEFT_LON = 21.0, -157.0  # map covers 17-21 N, 151-157 W like the manual example
W, H = 6 * PX_PER_DEG, 4 * PX_PER_DEG


def x_of(lon):
    return (lon - LEFT_LON) * PX_PER_DEG


def y_of(lat):
    return (TOP_LAT - lat) * PX_PER_DEG


def main():
    eye_lat, eye_lon = (float(sys.argv[1]), float(sys.argv[2])) if len(sys.argv) > 2 else (18 + 28 / 60, -(153 + 11 / 60))
    ex, ey = x_of(eye_lon), y_of(eye_lat)

    rng = random.Random(42)
    base = np.zeros((H, W, 3), dtype=np.uint8)
    base[:, :, 0] = 18
    base[:, :, 1] = 46
    base[:, :, 2] = 74
    noise = np.random.default_rng(7).normal(0, 6, (H, W, 1))
    base = np.clip(base + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(base, "RGB").convert("RGBA")

    d = ImageDraw.Draw(img)
    # a couple of islands upper-left (like Maui in the manual example)
    for cx, cy, r, col in [(x_of(-156.4), y_of(20.8), 46, (60, 96, 60)), (x_of(-156.1), y_of(20.6), 26, (74, 104, 66)),
                           (x_of(-155.6), y_of(20.9), 18, (66, 100, 62))]:
        d.ellipse([cx - r, cy - r * 0.7, cx + r, cy + r * 0.7], fill=col + (255,))

    # cloud layer: eyewall ring + log-spiral bands, blurred for satellite softness
    cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cl)
    for arm in range(4):
        th = arm * math.pi / 2
        while th < 3.6 * math.pi:
            r = 34 * math.exp(0.20 * th)
            if r > 360:
                break
            x = ex + r * math.cos(th + arm * math.pi / 2)
            y = ey + r * math.sin(th + arm * math.pi / 2) * 0.92
            a = max(20, int(200 * math.exp(-r / 260)))
            rad = 16 + r * 0.09
            cd.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(245, 248, 252, a))
            th += 0.12
    cd.ellipse([ex - 34, ey - 34, ex + 34, ey + 34], outline=(252, 253, 255, 235), width=16)
    cd.ellipse([ex - 22, ey - 22, ex + 22, ey + 22], fill=(235, 240, 248, 120))
    cl = cl.filter(ImageFilter.GaussianBlur(7))
    img.alpha_composite(cl)
    # clear eye on top of the blur
    d.ellipse([ex - 9, ey - 9, ex + 9, ey + 9], fill=(24, 40, 58, 255))
    d.ellipse([ex - 11, ey - 11, ex + 11, ey + 11], outline=(250, 252, 255, 200), width=3)

    # graticule every 1 degree + labels
    for i in range(7):
        x = i * PX_PER_DEG
        d.line([x, 0, x, H], fill=(255, 255, 255, 170), width=2)
        lon = int(LEFT_LON + i)
        d.text((x + 6, 12), f"{abs(lon)}°W", fill=(255, 255, 255, 220), font=ImageFont.load_default(size=22))
    for j in range(5):
        y = j * PX_PER_DEG
        d.line([0, y, W, y], fill=(255, 255, 255, 170), width=2)
        d.text((6, y + 4), f"{int(TOP_LAT - j)}°N", fill=(255, 255, 255, 220), font=ImageFont.load_default(size=22))

    out = f"sample_map_{int(eye_lat)}-{round((eye_lat % 1) * 60):02d}N_{abs(int(eye_lon))}-{round((abs(eye_lon) % 1) * 60):02d}W.png"
    img.convert("RGB").save(out)
    dms = lambda v: (int(abs(v)), int(round((abs(v) % 1) * 60)))
    print(out)
    print(f"ground truth eye: {dms(eye_lat)[0]}°{dms(eye_lat)[1]:02d}'N  {dms(eye_lon)[0]}°{dms(eye_lon)[1]:02d}'W")


if __name__ == "__main__":
    main()
