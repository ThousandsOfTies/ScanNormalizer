"""CLI interface for ScanNormalizer."""

from __future__ import annotations

import argparse
import subprocess
import sys

from . import pipeline
from .config import Settings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ScanNormalizer: normalize book scans and build searchable PDFs")
    ap.add_argument("--settings", help="Load settings.json as defaults (CLI flags override)")
    ap.add_argument("--src", dest="source_dir", help="Image folder or local PDF file")
    ap.add_argument("--ocr", nargs="?", const="auto", choices=["off", "auto", "redo"],
                    help="Recognize images, skip existing text, or redo invisible OCR (PDF default: auto)")
    ap.add_argument("--ocr-dpi", type=int, help="Rendering DPI for PDF OCR (default: 200)")
    ap.add_argument("--corrections", help="JSON edits: [page, original, replacement] or [page, line, original, replacement]")
    ap.add_argument("--reprocess", help="Redo OCR on specified PDF pages, keep all other pages unchanged")
    ap.add_argument("--page-settings", help="PDF page ranges with split, cut, dpi and redo overrides (JSON)")
    ap.add_argument("--review-limit", type=int, help="Max review thumbnails (default 24, 0 for CSV only)")
    ap.add_argument("--ocr-worker", action="store_true", help="Reuse CPU models between OCR batches within this job")
    ap.add_argument("--protect-figures", action="store_true", help="Protect diagrams and photos during image enhancement")
    ap.add_argument("--safe-dewarp", action="store_true", help="Use tilt only when the detected curvature is unreliable")
    ap.add_argument("--ocr-split", choices=["auto", "off", "ltr", "rtl"],
                    help="Read a PDF spread as separate halves in the chosen order")
    ap.add_argument("--pages", help="PDF input pages, 1-based. Example: 2,4-7. Output only these pages.")
    ap.add_argument("--normalize-pdf", action="store_true",
                    help="Rasterize PDF and apply the image pipeline instead of preserving source pages")
    ap.add_argument("--front", dest="front_dir", help="Optional front-matter folder (cover/TOC)")
    ap.add_argument("--out", dest="output_dir", help="Output folder")
    ap.add_argument("--include-avif", action="store_true", help="Include .avif files when collecting")
    ap.add_argument("--preview", dest="preview_count", type=int, help="Process only N evenly-sampled pages (skips PDF)")
    ap.add_argument("--no-dewarp", action="store_true", help="Skip 2D tilt/curvature dewarping")
    ap.add_argument("--crisp", dest="crisp_mode", choices=["off", "A", "B"], help="Crispening preset (default: A)")
    ap.add_argument("--no-single", action="store_true", help="Skip single-page PDF")
    ap.add_argument("--no-spread", action="store_true", help="Skip 2-in-1 spread PDF")
    ap.add_argument("--start-right", action="store_true", help="Put 1st spread page on the right (blank left)")
    ap.add_argument("--spread-rtl", action="store_true", help="Right-to-left spread order (vertical books)")
    ap.add_argument("--dpi", dest="pdf_dpi", type=int, help="Target PDF DPI (default: 300)")
    ap.add_argument("--gray", dest="pdf_gray_levels", type=int, choices=[4, 16, 256], help="Grayscale levels (default: 16)")
    ap.add_argument("--width-mm", dest="page_width_mm", type=float, help="Single-page width in mm (default: 182)")
    ap.add_argument("--name", dest="pdf_basename", help="Output PDF base filename (default: book)")
    ap.add_argument("--title", dest="pdf_title", help="PDF metadata title")
    ap.add_argument("--author", dest="pdf_author", help="PDF metadata author")
    ap.add_argument("--workers", type=int, help="Parallel worker count (0 = auto)")
    a = ap.parse_args(argv)

    s = Settings.from_json(a.settings) if a.settings else Settings()
    for key in (
        "reprocess", "page_settings", "review_limit", "source_dir", "front_dir", "output_dir", "preview_count", "crisp_mode",
        "pdf_dpi", "pdf_gray_levels", "page_width_mm", "pdf_basename",
        "pdf_title", "pdf_author", "workers", "ocr", "ocr_dpi", "ocr_split", "pages", "corrections",
    ):
        val = getattr(a, key)
        if val is not None:
            setattr(s, key, val)
    for key in ("ocr_worker", "protect_figures", "safe_dewarp"):
        if getattr(a, key):
            setattr(s, key, True)
    if a.include_avif:
        s.include_avif = True
    if a.normalize_pdf:
        s.normalize_pdf = True
    if a.no_dewarp:
        s.do_dewarp = False
    if a.no_single:
        s.make_single_pdf = False
    if a.no_spread:
        s.make_spread_pdf = False
    if a.start_right:
        s.spread_start_right = True
    if a.spread_rtl:
        s.spread_rtl = True

    last = {"stage": None, "pct": -1}

    def progress(stage: str, done: int, total: int) -> None:
        pct = int(done * 100 / max(total, 1))
        if stage != last["stage"] or pct >= last["pct"] + 20 or done == total:
            print(f"  {stage}: {done}/{total}", flush=True)
            last.update(stage=stage, pct=pct)

    try:
        pipeline.run(s, log=lambda m: print(m, flush=True), progress=progress)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    return 0
