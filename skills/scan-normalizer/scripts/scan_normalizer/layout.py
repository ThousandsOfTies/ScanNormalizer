"""Plan OCR in display coordinates. Only the hidden text is split."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pymupdf as pdf


def fingerprint(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as src:
        for buf in iter(lambda: src.read(1024 * 1024), b""):
            h.update(buf)
    return h.hexdigest()


def _unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Repeated key in page settings")
    return obj


def page_settings(path, digest, total, select):
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.get("source_sha256") != digest:
        raise ValueError("Page settings do not match this PDF. Use its *_pages.json template.")
    rules = data.get("pages")
    if set(data) != {"source_sha256", "pages"} or not isinstance(rules, dict):
        raise ValueError("Expected source_sha256 and pages in page settings")
    result = {}
    for spec, opts in rules.items():
        if not spec.strip() or not isinstance(opts, dict) or set(opts) - {"split", "dpi", "cut", "redo"}:
            raise ValueError(f"Invalid page settings for {spec!r}")
        dpi, cut, split = opts.get("dpi", 200), opts.get("cut", .5), opts.get("split", "auto")
        if (type(dpi) is not int or not 72 <= dpi <= 600 or type(opts.get("redo", False)) is not bool
                or split not in ("auto", "ltr", "rtl", "off")
                or type(cut) not in (int, float) or not .1 <= cut <= .9
                or ("cut" in opts and split not in ("ltr", "rtl"))):
            raise ValueError(f"Invalid split, cut, dpi or redo for pages {spec}")
        for n in select(spec, total):
            if n in result:
                raise ValueError(f"Overlapping page settings on page {n}")
            result[n] = opts
    return result


def image_pair(page):
    r = page.rect
    if r.width <= r.height:
        return False
    rects = [pdf.Rect(i["bbox"]) * page.rotation_matrix for i in page.get_image_info()]
    large = sorted((b for b in rects if b.height >= .8*r.height and b.width >= .38*r.width),
                   key=lambda b: b.x0)
    return (len(large) == 2 and abs(large[0].x1-r.width/2) < .05*r.width
            and abs(large[1].x0-r.width/2) < .05*r.width)


def gutter(page):
    """Find tall whitespace between printed halves. Never cut through a table line."""
    r = page.rect
    if not 1.12 <= r.width / r.height <= 1.85:
        return None
    scale = min(96/72, 1400/r.width)
    pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY, annots=False)
    w, h = pix.width, pix.height
    if min(w, h) < 120:
        return None
    ink = np.frombuffer(pix.samples, dtype=np.uint8).reshape(h, w) < 185
    body = ink[int(.05*h):int(.95*h)]
    # A continuous fine rule across the center may be the border of a chart.
    if body[:, int(.4*w):int(.6*w)].all(axis=1).any():
        return None
    white = body.mean(axis=0) < .002
    edges = np.diff(np.r_[0, white, 0])
    candidates = []
    for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        mid = (a+b)/(2*w)
        if not (.43 <= mid <= .57 and .03*w <= b-a <= .16*w):
            continue
        if min(body[:, :a].mean(), body[:, b:].mean()) < .005:
            continue
        if min(body[:, :a].any(axis=1).sum(), body[:, b:].any(axis=1).sum()) < .07*h:
            continue
        candidates.append(.5 if a+.008*w <= w/2 <= b-.008*w else float(mid))
    return min(candidates, key=lambda x: abs(.5-x), default=None)


def plan(page, mode, cut=None):
    if mode == "off" or mode in ("ltr", "rtl"):
        return mode, (None if mode == "off" else cut or .5), "manual"
    if image_pair(page):
        return "ltr", .5, "images"
    x = gutter(page)
    if x is not None:
        return "ltr", x, "gutter"
    return "off", None, "single"


def regions(cut):
    if cut is None:
        return [(0, 0, 1, 1)]
    return [(0, 0, cut, 1), (cut, 0, 1-cut, 1)]


def clear_center(page):
    r = page.rect
    if not 1.12 <= r.width / r.height <= 1.85:
        return False
    pix = page.get_pixmap(matrix=pdf.Matrix(1024/r.width, 1024/r.width),
                          colorspace=pdf.csGRAY, annots=False)
    ink = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width) < 185
    mid = pix.width // 2
    return bool(not ink[:, mid-3:mid+3].any() and ink[:, :mid].any() and ink[:, mid:].any())
