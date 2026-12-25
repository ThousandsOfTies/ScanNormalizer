"""User-facing settings for ScanNormalizer (JSON serializable)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields


@dataclass
class Settings:
    # --- I/O ---
    source_dir: str = ""          # Main body images folder (subfolders walked recursively)
    front_dir: str = ""           # Optional front-matter folder (cover, title, TOC)
    output_dir: str = ""          # Output directory for intermediate folders and PDFs
    include_avif: bool = False    # Exclude .avif by default (often duplicate cover downloads)
    ocr: str | None = None        # default auto for PDFs, off for image folders
    ocr_dpi: int = 200
    ocr_split: str = "auto"
    pages: str = ""
    normalize_pdf: bool = False
    corrections: str = ""
    page_settings: str = ""
    reprocess: str = ""
    review_limit: int = 24
    ocr_worker: bool = False
    protect_figures: bool = False
    safe_dewarp: bool = False

    # --- Pipeline steps ---
    do_dewarp: bool = True        # 2D tilt and page-curvature correction
    crisp_mode: str = "A"         # "off" | "A" (natural) | "B" (strong print black)
    make_single_pdf: bool = True  # 1 image = 1 page PDF
    make_spread_pdf: bool = True  # 2-in-1 spread PDF
    spread_start_right: bool = False  # Place 1st page on the right (blank left)
    spread_rtl: bool = False      # Right-to-left binding (vertical Japanese books)
    preview_count: int = 0        # >0: sample N representative pages only (for quick check)

    # --- PDF ---
    pdf_basename: str = "book"    # Outputs <name>_single.pdf and/or <name>_2in1.pdf
    pdf_title: str = ""           # PDF metadata title
    pdf_author: str = ""          # PDF metadata author
    pdf_dpi: int = 300            # Target DPI for body pages in PDF
    pdf_gray_levels: int = 16     # 16 (4-bit, recommended) | 4 (2-bit, compact) | 256 (8-bit)
    page_width_mm: float = 182.0  # Physical single-page width in mm (B5=182, A5=148, A4=210)
    color_jpeg_quality: int = 88  # JPEG quality for color pages (e.g. cover) in PDF

    # --- Intermediate images & performance ---
    jpeg_quality: int = 92
    workers: int = 0              # 0 = auto

    def resolved_workers(self) -> int:
        if self.workers and self.workers > 0:
            return self.workers
        return min(16, max(1, (os.cpu_count() or 4) - 2))

    def to_json(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, path: str) -> "Settings":
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        valid = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in valid})
