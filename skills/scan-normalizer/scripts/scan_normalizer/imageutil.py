"""Shared image helpers (color/blank detection and JPEG save options)."""

from __future__ import annotations

import os
import shutil

import numpy as np
from PIL import Image

COLOR_CHROMA_THRESHOLD = 18
COLOR_PIXEL_RATIO = 0.005


def is_color_image(im: Image.Image) -> bool:
    """Return True if the page contains significant color (e.g. cover art)."""
    if im.mode not in ("RGB", "RGBA", "CMYK", "YCbCr", "P"):
        return False
    rgb = np.asarray(im.convert("RGB").resize((200, 260), Image.Resampling.BILINEAR), dtype=np.int16)
    chroma = np.maximum(np.abs(rgb[:, :, 0] - rgb[:, :, 1]), np.abs(rgb[:, :, 1] - rgb[:, :, 2]))
    return float(np.mean(chroma > COLOR_CHROMA_THRESHOLD)) > COLOR_PIXEL_RATIO


def is_blank_page(im: Image.Image, min_level: int = 245) -> bool:
    """Return True if even the darkest pixel is >= min_level."""
    lo, _ = im.convert("L").getextrema()
    return lo >= min_level


def jpeg_save_kwargs(im: Image.Image, quality: int) -> dict:
    kw = {"quality": quality, "subsampling": 0}
    dpi = im.info.get("dpi")
    if dpi:
        kw["dpi"] = dpi
    return kw


def copy_as_jpeg(src: str, dst: str, quality: int) -> None:
    """Copy JPEG verbatim without recompression; convert other formats to JPEG."""
    if os.path.splitext(src)[1].lower() in (".jpg", ".jpeg"):
        shutil.copy2(src, dst)
        return
    with Image.open(src) as im:
        im.load()
        out = im.convert("RGB") if im.mode not in ("L", "RGB") else im
        out.save(dst, format="JPEG", **jpeg_save_kwargs(im, quality))
