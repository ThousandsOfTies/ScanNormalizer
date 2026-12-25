"""Step 4: Compact, mosquito-noise-free PDF builder (single-page and 2-in-1 spread)."""

from __future__ import annotations

import io
import struct
import zlib

import numpy as np
from PIL import Image
import pymupdf

from .imageutil import is_color_image
from .pdfocr import overlay

WHITE_SNAP = 247
BLANK_LEVEL = 247
COLOR_MAX_WIDTH_PX = 2150
MM_PER_INCH = 25.4
PT_PER_INCH = 72.0


def encode_gray_png(arr: np.ndarray, bits: int) -> bytes:
    """Encode 8-bit grayscale array to lossless 2/4/8-bit grayscale PNG (filter 0 None)."""
    h, w = arr.shape
    if bits == 8:
        buf = io.BytesIO()
        Image.fromarray(arr, "L").save(buf, format="PNG", optimize=False, compress_level=6)
        return buf.getvalue()
    levels = (1 << bits) - 1
    q = np.rint(arr.astype(np.float32) * (levels / 255.0)).astype(np.uint8)
    per_byte = 8 // bits
    rem = (-w) % per_byte
    if rem:
        q = np.pad(q, ((0, 0), (0, rem)), constant_values=levels)
    packed = np.zeros((h, q.shape[1] // per_byte), dtype=np.uint8)
    for k in range(per_byte):
        packed |= q[:, k::per_byte] << (8 - bits * (k + 1))
    rows = np.hstack([np.zeros((h, 1), dtype=np.uint8), packed])
    idat = zlib.compress(rows.tobytes(), 6)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, bits, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def encode_page(path: str, dpi: int, gray_levels: int, page_width_mm: float, color_quality: int):
    """Prepare one page stream for PDF embedding. Returns (h/w ratio, bytes|None, kind)."""
    with Image.open(path) as im:
        im.load()
        w0, h0 = im.size
        ratio = h0 / w0
        if is_color_image(im):
            rgb = im.convert("RGB")
            if w0 > COLOR_MAX_WIDTH_PX:
                s = COLOR_MAX_WIDTH_PX / w0
                rgb = rgb.resize((round(w0 * s), round(h0 * s)), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=color_quality, subsampling=0, optimize=True)
            return ratio, buf.getvalue(), "color"

        gray = im.convert("L")
        if gray.getextrema()[0] >= BLANK_LEVEL:
            return ratio, None, "blank"
        target_w = round(page_width_mm / MM_PER_INCH * dpi)
        if target_w < w0:
            gray = gray.resize((target_w, round(h0 * target_w / w0)), Image.Resampling.LANCZOS)
        arr = np.asarray(gray, dtype=np.uint8)
        arr = np.where(arr >= WHITE_SNAP, 255, arr).astype(np.uint8)
        bits = {4: 2, 16: 4}.get(gray_levels, 8)
        return ratio, encode_gray_png(arr, bits), f"gray{gray_levels}"


def _page_size_pt(encoded, page_width_mm: float):
    pw = page_width_mm / MM_PER_INCH * PT_PER_INCH
    ratios = [r for r, _, _ in encoded]
    med = float(np.median(ratios[1:] if len(ratios) > 1 else ratios))
    return pw, round(pw * med, 2)


def _finish(doc, out_path: str, title: str, author: str) -> None:
    meta = {}
    if title:
        meta["title"] = title
    if author:
        meta["author"] = author
    if meta:
        doc.set_metadata(meta)
    doc.save(out_path, garbage=4, deflate=True)
    doc.close()


def _place(page, rect, item, record):
    if item is None or item[1] is None:
        return
    page.insert_image(rect, stream=item[1], keep_proportion=True)
    if record:
        # Match the centered image, including the margins of nonstandard pages.
        with Image.open(io.BytesIO(item[1])) as im:
            factor = min(rect.width / im.width, rect.height / im.height)
            dx = (rect.width - im.width * factor)/2
            dy = (rect.height - im.height * factor)/2
        overlay(page, record["lines"], rect + (dx, dy, -dx, -dy))


def build_single_pdf(encoded, out_path: str, page_width_mm: float, title: str = "", author: str = "", records=None) -> int:
    pw, ph = _page_size_pt(encoded, page_width_mm)
    doc = pymupdf.open()
    for i, item in enumerate(encoded):
        page = doc.new_page(width=pw, height=ph)
        _place(page, page.rect, item, records[i] if records else None)
    n = doc.page_count
    _finish(doc, out_path, title, author)
    return n


def build_spread_pdf(
    encoded,
    out_path: str,
    page_width_mm: float,
    start_right: bool = False,
    rtl: bool = False,
    title: str = "",
    author: str = "",
    records=None,
) -> int:
    """Build 2-in-1 spread PDF.

    LTR (default): pair (p0, p1) -> p0 on left, p1 on right.
    RTL (rtl=True): pair (p0, p1) -> p0 on right, p1 on left (vertical Japanese books).
    """
    pw, ph = _page_size_pt(encoded, page_width_mm)
    items = ([None] if start_right else []) + list(enumerate(encoded))
    left = pymupdf.Rect(0, 0, pw, ph)
    right = pymupdf.Rect(pw, 0, 2 * pw, ph)
    doc = pymupdf.open()
    for i in range(0, len(items), 2):
        page = doc.new_page(width=2 * pw, height=ph)
        first = items[i]
        second = items[i + 1] if i + 1 < len(items) else None
        slots = ((right, first), (left, second)) if rtl else ((left, first), (right, second))
        for rect, item in slots:
            if item is not None:
                index, data = item
                _place(page, rect, data, records[index] if records else None)
    n = doc.page_count
    _finish(doc, out_path, title, author)
    return n
