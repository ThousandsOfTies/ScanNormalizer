"""Step 3: Halftone-safe text crispening (UnsharpMask + S-curve LUT)."""

from __future__ import annotations

import shutil

import numpy as np
from PIL import Image, ImageFilter

from .imageutil import is_blank_page, is_color_image, jpeg_save_kwargs


def build_ink_curve(black_in: float, black_out: float, mid_pivot: float, power_dark: float) -> list[int]:
    lut = []
    for x in range(256):
        xf = float(x)
        if xf <= black_in:
            y = black_out * (xf / max(black_in, 1.0)) ** 1.35
        elif xf < mid_pivot:
            t = (xf - black_in) / (mid_pivot - black_in)
            t_curve = (t ** power_dark) * (1.0 - 0.25 * t) + 0.25 * t ** 2
            y = black_out + (mid_pivot - black_out) * t_curve
        elif xf < 252.0:
            t = (xf - mid_pivot) / (252.0 - mid_pivot)
            y = mid_pivot + (255.0 - mid_pivot) * t ** 0.96
        else:
            y = 255.0
        lut.append(int(round(np.clip(y, 0, 255))))
    return lut


PRESETS = {
    "A": {  # Natural crisp (recommended)
        "usm": dict(radius=1.2, percent=105, threshold=28),
        "curve": dict(black_in=78.0, black_out=18.0, mid_pivot=208.0, power_dark=1.40),
    },
    "B": {  # Strong print black
        "usm": dict(radius=1.25, percent=130, threshold=26),
        "curve": dict(black_in=92.0, black_out=8.0, mid_pivot=212.0, power_dark=1.55),
    },
}
_LUT_CACHE: dict[str, list[int]] = {}


def get_lut(mode: str) -> list[int]:
    if mode not in _LUT_CACHE:
        _LUT_CACHE[mode] = build_ink_curve(**PRESETS[mode]["curve"])
    return _LUT_CACHE[mode]


def enhance(im: Image.Image, mode: str) -> Image.Image:
    sharp = im.filter(ImageFilter.UnsharpMask(**PRESETS[mode]["usm"]))
    lut = get_lut(mode)
    return sharp.point(lut if sharp.mode == "L" else lut * len(sharp.getbands()))


def process_page(src: str, dst: str, mode: str, jpeg_quality: int = 92) -> str:
    with Image.open(src) as im:
        im.load()
        if is_color_image(im):
            shutil.copy2(src, dst)
            return "color_copy"
        if is_blank_page(im):
            shutil.copy2(src, dst)
            return "blank_copy"
        enhance(im, mode).save(dst, format="JPEG", **jpeg_save_kwargs(im, jpeg_quality))
    return "enhanced"
