---
name: scan-normalizer
license: MIT
description: >-
  Normalize book and document scan images into clean, compact PDFs: collect and
  renumber images across subfolders, deskew and dewarp page curvature (spine curl),
  crisp faded text while preserving gray code boxes and diagrams, and build
  mosquito-noise-free 4-bit/2-bit lossless grayscale single-page or 2-in-1 spread
  PDFs. Use when the user asks to clean up, straighten, dewarp, sharpen/crisp,
  renumber, or convert scanned book pages to PDF.
---

# ScanNormalizer

Run the bundled Python CLI [scripts/run.py](./scripts/run.py) to normalize scanned book pages without modifying the original files.

## Workflow

1. **Confirm inputs and intent** (ask only what is genuinely ambiguous):
   - `--src`: main body folder (subfolders like `001`..`012` are walked recursively in natural numeric order).
   - `--front` (optional): front-matter folder (cover, title page, TOC) prepended before body pages.
   - Output folder `--out` (never overwrite originals unless explicitly requested).
   - PDF layout: single-page (`_single.pdf`), 2-in-1 spread (`_2in1.pdf`), or both; left-to-right (default) vs right-to-left (`--spread-rtl`); 1st page on right (`--start-right`).

2. **Preview first on new books** (recommended before processing hundreds of pages):
   ```powershell
   python "<skill_dir>/scripts/run.py" --src "<body_dir>" --out "<out_dir>_preview" --preview 4
   ```
   - Inspect 1–2 output pages from `02_dewarped` and `03_crisp` (and `_dewarp_stats.csv`) to verify alignment and crispness (`A` = natural default, `B` = stronger print black, `off` = skip).

3. **Run full normalization**:
   ```powershell
   python "<skill_dir>/scripts/run.py" `
     --src "<body_dir>" `
     --front "<front_dir>" `
     --out "<out_dir>" `
     --name "<pdf_basename>" `
     --crisp A `
     --dpi 300 `
     --gray 16
   ```
   Useful flags:
   - `--no-dewarp` / `--crisp off|A|B`
   - `--no-single` / `--no-spread` / `--start-right` / `--spread-rtl`
   - `--dpi 300|350|400`, `--gray 16|4|256` (`16` = best quality/size balance, `4` = ultra-compact ~half size), `--width-mm 182` (B5=182, A5=148, A4=210)
   - `--title "..."` `--author "..."` `--workers 0` (0 = auto)
   - `--include-avif` (disabled by default to avoid duplicate Amazon cover `.avif` alongside `.jpg`)
   - `--settings <path/to/settings_used.json>` (re-run or tweak a previous job)

4. **Verify results after completion**:
   - Check `01_collected/_mapping.csv` (first/last page order and total count).
   - Check `02_dewarped/_dewarp_stats.csv` and the console summary for any flagged pages (`rms_after > 4.5`).
   - Visually inspect any flagged page. If a single diagram-heavy page over-warped, either replace that page in `02_dewarped/` with its `01_collected/` original and re-run from there (`--no-dewarp`), or adjust constants per [references/troubleshooting.md](./references/troubleshooting.md).

## When Tuning or Fixing Edge Cases
Read [references/troubleshooting.md](./references/troubleshooting.md) only when diagnosing failures (e.g., 3D diagonal diagrams, vertical Japanese text, two-color printing, halftone noise, or PDF size tuning).
