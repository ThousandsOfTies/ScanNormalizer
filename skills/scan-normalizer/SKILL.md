---
name: scan-normalizer
license: MIT
description: >-
  Create searchable PDFs locally with NDLOCR-Lite (tested with Japanese and English). Use for PDFの文字認識、
  透明テキスト、再OCR、見開きの読み順や誤認識の確認、PDF24との精度比較, adding text to image-only pages, or
  normalizing scanned book image folders. Collect and renumber images, deskew
  and dewarp pages, enhance faded text, and build compact single or spread PDFs.
---

# ScanNormalizer

Preserve the original. Use a separate local output directory.
Never upload books to compare OCR. Use the user's existing OCR PDF as a baseline.
Output text, JSON, logs, and the OCR cache can contain private data. Keep those outside source control.

## Run from the installed skill

On every job, resolve `<skill_dir>` to the folder containing this SKILL.md and use its launcher directly.
Use absolute paths for the inputs and outputs. Keep the user's working directory.

- Windows PowerShell: `& "<skill_dir>/scripts/launch.cmd" --src "<input>" --out "<output>"`
- macOS/Linux: `sh "<skill_dir>/scripts/launch.sh" --src "<input>" --out "<output>"`

The launcher handles Python 3.11, an isolated environment and OCR dependencies automatically.
Run the requested operation immediately. No clone, manual pip install, activation or separate setup step is needed.
When missing, Python is obtained using a SHA-256-verified uv archive from GitHub.
The first job installs packages from PyPI. NDLOCR-Lite downloads model weights from the National Diet Library
when OCR is needed. This may require network and cache write permission. Reuse the same launcher on retry.
Use `--setup-only` solely for an explicit preflight or offline preparation request. Use `--compare` for scoring.
See [runtime setup](references/setup.md) for recovery and cache locations.

## OCR and PDF input

1. Inspect page count, text, orientation and layout. Start with representative PDF pages.
   Passing `--src input.pdf --out sample --name trial --pages 2,6-7`
   writes a subset **only**. Omit `--pages` to generate the entire file. `--preview N` samples N pages and skips PDF creation.
2. The default preserves the PDF appearance and skips pages with text. For PDF24 or other
   invisible text that needs replacing, specify `--ocr redo`. Visible text is preserved.
   A page containing even a visible page number may be skipped. Never rasterize it silently.
   Auto splitting checks paired images, gutters and nearby spreads, reading left to right.
   Force `--ocr-split ltr` or `rtl` as appropriate. Use `off` for landscape charts. Default OCR DPI is 200.
   For larger jobs consider `--ocr-worker` to reuse models within this run.
3. Only for explicitly requested image cleanup of a PDF, use `--normalize-pdf` to rasterize.
   This mode rebuilds page geometry and discards original text, annotations, and links.
   Choose `--ocr off` for cleanup alone. For image folders add `--ocr` to the workflow below
   to recognize before downsampling, reusing each result for both layouts.
4. Check the private `*_review.html` contact sheet, `*_review.csv`, `*_ocr.txt` and `*_ocr.json`. Check sample searches, text positions and
   renderings in `*_ocr.pdf`. A low line detection score is a review hint, not transcription accuracy.
   Re-run in the same output folder to reuse unchanged recognized regions. To correct a line,
   pass `--corrections edits.json` with e.g. `[[5, "食品口ス", "食品ロス"]]`, using a unique match
   on the original PDF page (or sequential image number for the image pipeline). Choose a new
   `--name` to preserve the uncorrected output.
5. For regional edits and `--reprocess` (keep the complete input PDF) read [review and page settings](references/review.md). Check suspected numbering errors against the image. Never apply guessed numbers automatically.
6. For a measured comparison follow [the evaluation procedure](references/ocr-evaluation.md).

## Image folder workflow

Optional image-only flags also apply when explicitly rebuilding a PDF. Try `--safe-dewarp` for uncertain curvature and `--protect-figures` for mixed text and photos. Inspect the preview for missing or damaged diagrams.

1. **Confirm inputs and intent** (ask only what is genuinely ambiguous):
   - `--src`: main body folder (subfolders like `001`..`012` are walked recursively in natural numeric order).
   - `--front` (optional): front-matter folder (cover, title page, TOC) prepended before body pages.
   - Output folder `--out` (never overwrite originals unless explicitly requested).
   - PDF layout: single-page (`_single.pdf`), 2-in-1 spread (`_2in1.pdf`), or both; left-to-right (default) vs right-to-left (`--spread-rtl`); 1st page on right (`--start-right`).

2. **Preview first on new books** (recommended before processing hundreds of pages):
   ```powershell
   & "<skill_dir>/scripts/launch.cmd" --src "<body_dir>" --out "<out_dir>_preview" --preview 4
   ```
   - Inspect 1–2 output pages from `02_dewarped` and `03_crisp` (and `_dewarp_stats.csv`) to verify alignment and crispness (`A` = natural default, `B` = stronger print black, `off` = skip).

3. **Run full normalization**:
   ```powershell
   & "<skill_dir>/scripts/launch.cmd" `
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
