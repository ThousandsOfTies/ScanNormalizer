"""Searchable PDF output, with rotation-aware coordinates and opt-in replacement."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import tempfile

from PIL import Image
import pymupdf as pdf

from . import recognize


def select_pages(spec, total, preview=0):
    if not spec:
        numbers = list(range(1, total + 1))
    else:
        selected = set()
        for token in spec.split(","):
            left, dash, right = token.strip().partition("-")
            first, last = int(left), int(right if dash else left)
            if not 1 <= first <= last <= total:
                raise ValueError(f"Page range outside 1..{total}: {token}")
            selected.update(range(first, last + 1))
        numbers = sorted(selected)
    if 0 < preview < len(numbers):
        return [numbers[round(i*(len(numbers)-1)/max(1, preview-1))] for i in range(preview)]
    return numbers


def is_spread(page):
    r = page.rect
    if r.width <= r.height:
        return False
    rects = [pdf.Rect(i["bbox"]) * page.rotation_matrix for i in page.get_image_info()]
    large = sorted((b for b in rects if b.height >= .8*r.height and b.width >= .38*r.width),
                   key=lambda b: b.x0)
    return len(large) == 2 and abs(large[0].x1-r.width/2) < .05*r.width and abs(large[1].x0-r.width/2) < .05*r.width


def _regions(page, mode):
    if mode in ("ltr", "rtl") or (mode == "auto" and is_spread(page)):
        return [(0, 0, .5, 1), (.5, 0, .5, 1)]
    return [(0, 0, 1, 1)]


def rasterize(s, out, cancel):
    """Only the new copy is rasterized, on explicit request."""
    folder = Path(out) / "00_rendered"
    folder.mkdir(exist_ok=True)
    if not 72 <= s.pdf_dpi <= 600:
        raise ValueError("For PDF normalization choose --dpi between 72 and 600")
    with pdf.open(s.source_dir) as doc:
        if doc.needs_pass or not doc.is_pdf or doc.get_sigflags() > 0:
            raise ValueError("Use an unlocked, unsigned PDF")
        numbers = select_pages(s.pages, len(doc), s.preview_count)
        images = []
        for n in numbers:
            cancel()
            page = doc[n-1]
            target = folder / f"p{n:06d}.png"
            scale = min(s.pdf_dpi/72, 5200/max(page.rect.width, page.rect.height))
            page.get_pixmap(matrix=pdf.Matrix(scale, scale), annots=False).save(target)
            images.append((str(target), "body"))
        return images


def _tasks(doc, numbers, s, existing):
    for i, n in enumerate(numbers):
        page = doc[i]
        text = page.get_text()
        if text.strip():
            # Visible text (including diagrams with labels) is never stripped.
            spans = page.get_texttrace() if s.ocr == "redo" else []
            if not spans or any(t["type"] != 3 for t in spans):
                existing[n] = dict(page=n, status="existing", text=text, lines=[])
                continue
        for region in _regions(page, s.ocr_split):
            x, y, w, h = region
            area = page.rect
            clip = pdf.Rect(x*area.width, y*area.height, (x+w)*area.width, (y+h)*area.height)
            scale = min(s.ocr_dpi/72, 5200/max(clip.width, clip.height))
            pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=clip, annots=False)
            yield n, region, Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


@lru_cache(maxsize=1)
def _font():
    return pdf.Font("japan")


def overlay(page, lines, area=None):
    """One invisible text run per line. Embed a Unicode font for PDF.js without external CMaps."""
    if not lines:
        return
    area = page.rect if area is None else area
    font = _font()
    resources = {row[4] for row in page.get_fonts()}
    name = "ScanOCR"
    while name in resources:
        name += "X"
    page.insert_font(fontname=name, fontbuffer=font.buffer)
    shape = page.new_shape()
    for line in lines:
        text = line["text"].replace("\n", " ").replace("\r", " ")
        if not text.strip():
            continue
        a, b, c, d = line["box"]
        x, y = area.x0 + a*area.width, area.y0 + b*area.height
        w, h = (c-a)*area.width, (d-b)*area.height
        vertical = line["vertical"]
        length, thickness = (h, w) if vertical else (w, h)
        size = thickness / (font.ascender - font.descender)
        if size <= 0 or length <= 0:
            continue
        stretch = length / max(0.001, font.text_length(text, fontsize=size))
        origin = pdf.Point(x + thickness - size*font.ascender, y) if vertical else pdf.Point(x, y+size*font.ascender)
        origin *= page.derotation_matrix
        rotation = (page.rotation - 90 * int(vertical)) % 360
        scale = pdf.Matrix(1, stretch) if rotation % 180 else pdf.Matrix(stretch, 1)
        shape.insert_text(origin, text, fontname=name, fontsize=size, rotate=rotation,
                          render_mode=3, morph=(origin, scale))
    shape.commit()


def _remove_invisible(page):
    # Redaction rectangles are in unrotated page space. Avoid modifying links,
    # existing redactions, widgets or annotations on a scanned page.
    if page.get_links() or page.first_annot or page.first_widget:
        raise ValueError(f"Page {page.number+1} has links or annotations. Use --ocr auto.")
    rotation = page.rotation
    try:
        page.set_rotation(0)
        page.add_redact_annot(page.rect, fill=False, cross_out=False)
        page.apply_redactions(images=0, graphics=0, text=0)
    finally:
        page.set_rotation(rotation)
    if page.get_text().strip():
        raise ValueError(f"Could not safely remove old OCR on page {page.number+1}")


def _save(doc, output):
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        path = Path(temp) / "ocr.pdf"
        doc.save(path, garbage=3, deflate=True, deflate_fonts=True)
        with pdf.open(path) as check:
            if len(check) != len(doc):
                raise ValueError("Incomplete output PDF")
        path.replace(output)


def run_pdf(s, out, base, log, cancel):
    src = Path(s.source_dir)
    dest = Path(out)/f"{base}_ocr.pdf"
    if dest.resolve() == src.resolve():
        raise ValueError("Output would overwrite the input PDF")
    with pdf.open(src) as doc:
        if doc.needs_pass or not doc.is_pdf or doc.get_sigflags() > 0:
            raise ValueError("Use an unlocked, unsigned PDF")
        numbers = select_pages(s.pages, len(doc), s.preview_count)
        if len(numbers) != len(doc):
            doc.select([n-1 for n in numbers])
        existing = {}
        edits = recognize.read_edits(s.corrections)
        new = recognize.collect_lines(_tasks(doc, numbers, s, existing), out, log, cancel)
        records = [existing[n] if n in existing else recognize.page_record(n, new[n], s.ocr_split == "rtl")
                   for n in numbers]
        recognize.apply_edits(records, edits)
        for i, row in enumerate(records):
            cancel()
            n = row["page"]
            if n in existing:
                continue
            page = doc[i]
            old = page.get_text()
            if old.strip() and not row["lines"]:
                row.update(status="kept_empty", text=old)
            elif row["lines"] and not s.preview_count:
                before = page.get_pixmap(annots=False).digest
                if old.strip():
                    _remove_invisible(page)
                overlay(page, row["lines"])
                if before != page.get_pixmap(annots=False).digest or not page.get_text().strip():
                    raise ValueError(f"Rendering or text verification failed on page {n}")
        recognize.export(records, out, base)
        outputs = []
        if not s.preview_count:
            cancel()
            _save(doc, dest)
            outputs.append(str(dest))
        log(f"OCR: {len(numbers)} pages, preserved {len(existing)} existing pages. Output: {out}")
        return dict(pdfs=outputs, flagged=[r["page"] for r in records if r["status"] in ("empty", "kept_empty")],
                    final_dir=str(out))
