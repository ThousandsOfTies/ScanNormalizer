"""Rank suspicious OCR pages. These checks never change the recognized text."""
from __future__ import annotations

import base64
from collections import Counter, defaultdict
from html import escape
import io
from pathlib import Path
from statistics import median
import unicodedata

from PIL import Image
import pymupdf as pdf


def _flag(row, code, priority, focus=None):
    if code not in row["issues"]:
        row["issues"].append(code)
    if priority > row["priority"]:
        row["priority"] = priority
        row["focus_line"] = focus


def _check_sequences(rows):
    # Group short labels by their recurring vertical and horizontal positions.
    # Fold left/right title centers together, keeping their actual reading order.
    groups = defaultdict(list)
    for r in rows:
        if r["status"] != "ocr":
            continue
        cut = r.get("layout", {}).get("cut")
        for i, line in enumerate(r["lines"], 1):
            text = unicodedata.normalize("NFKC", line["text"]).strip()
            if not 1 <= len(text) <= 4:
                continue
            x0, y, x1, _ = line["box"]
            if .23 < y < .87:
                continue
            x = (x0+x1)/2
            if cut:
                x = x/cut if x < cut else (x-cut)/(1-cut)
            key = (round(x*10), round(y*40))
            groups[key].append((r, i, text))
    for seq in groups.values():
        if len(seq) < 5:
            continue
        # Numeric anchors must support the same sequence on both sides.
        anchors = {j: int(t)-j for j, (_, _, t) in enumerate(seq) if t.isdecimal()}
        if not anchors:
            continue
        offset, count = Counter(anchors.values()).most_common(1)[0]
        if count < max(4, len(seq)*.6):
            continue
        good = [j for j, v in anchors.items() if v == offset]
        for j in range(good[0]+1, good[-1]):
            row, line, _ = seq[j]
            if anchors.get(j) != offset:
                _flag(row, f"sequence_expected_{offset+j}", 95, line)


def analyze(rows):
    for ix, row in enumerate(rows):
        row.update(priority=0, issues=[], switches=0, focus_line=None)
        if row["status"] in ("empty", "kept_empty"):
            _flag(row, "empty", 100)
            continue
        if not row["lines"]:
            continue
        lines = row["lines"]
        cut = row.get("layout", {}).get("cut") or .5
        sides = []
        for line in lines:
            a, _, b, _ = line["box"]
            if b <= cut+.005:
                sides.append(0)
            elif a >= cut-.005:
                sides.append(1)
        row["switches"] = sum(a != b for a, b in zip(sides, sides[1:]))
        if (row["switches"] >= max(6, .4*len(sides)) and len(sides) >= .85*len(lines)
                and min(sides.count(0), sides.count(1)) >= 4):
            _flag(row, "interleaved", 90)
        if row.get("layout", {}).get("cut") and len(set(sides)) <= 1:
            _flag(row, "empty_side", 65)
        near = [len(other["text"]) for other in rows[max(0, ix-3):ix+4]
                if other is not row and other["status"] == "ocr"
                and abs(other["page"]-row["page"]) <= 3]
        if len(near) >= 3 and len(row["text"]) < .15*median(near):
            _flag(row, "sparse", 60)
        weak = [j for j, line in enumerate(lines) if line["detection"] < .5 and not line.get("corrected")]
        if weak and len(weak)/len(lines) >= .1:
            worst = min(weak, key=lambda j: lines[j]["detection"])
            _flag(row, "low_detection", 20+round(30*len(weak)/len(lines)), worst+1)
    _check_sequences(rows)
    return sorted((r for r in rows if r["issues"]), key=lambda r: -r["priority"])


def _crop(row, index, doc, images):
    pos = row["focus_line"]
    if pos:
        x0, y0, x1, y1 = row["lines"][pos-1]["box"]
        box = (max(0, x0-.06), max(0, y0-.04), min(1, x1+.06), min(1, y1+.04))
    else:
        box = (0, 0, 1, 1)
    if doc is not None:
        page = doc[index]
        rect = pdf.Rect(box) * pdf.Matrix(page.rect.width, page.rect.height)
        scale = min(3, 1024/max(rect.width, rect.height, 1))
        pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=rect, annots=False)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    else:
        with Image.open(images[index]) as src:
            image = src.crop(tuple(round(x*d) for x,d in zip(box, src.size*2))).convert("RGB")
    image.thumbnail((960, 560))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


LABELS = {"empty": "文字を検出できません", "interleaved": "左右を行き来する読み順",
          "empty_side": "片側の文字がありません", "sparse": "周囲より文字が少ない",
          "low_detection": "検出値の低い行が多い"}


def _label(code):
    if code.startswith("sequence_expected_"):
        return "連番の候補 " + code.rsplit("_", 1)[-1]
    return LABELS[code]


def build(rows, out, name, limit, *, doc=None, images=None):
    ranked = analyze(rows)
    if limit:
        path = Path(out)/f"{name}_review.html"
        index = {r["page"]: i for i, r in enumerate(rows)}
        with path.open("w", encoding="utf8") as f:
            f.write("""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>OCRの確認候補</title><style>
body{margin:2em auto;padding:0 1em;max-width:940px;background:#f0f4f7;color:#183142;font:16px/1.6 system-ui}
article{background:white;border:1px solid #ccd8df;border-radius:10px;margin:1em 0;padding:1em}
h2{font-size:1.05em;margin:0 0 1em;color:#075e60}img{max-width:100%;display:block;margin:auto}
pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;max-height:15em;overflow:auto;background:#f5f7fa;padding:1em}
</style><body><h1>OCRの確認候補</h1>""")
            f.write(f"<p>全{len(rows)}ページ中 {len(ranked)}ページが候補です。優先順に上位{min(limit,len(ranked))}件を表示します。"
                    "検出値は文字の正答率を示すものではありません。連番は原画像で確認してください。</p>")
            for row in ranked[:limit]:
                n, pos = row["page"], row["focus_line"]
                preview = _crop(row, index[n], doc, images)
                text = row["lines"][pos-1]["text"] if pos else row["text"]
                where = f"ページ {n}" + (f" ｜ 行 {pos}" if pos else "")
                reason = "・".join(map(_label, row["issues"]))
                f.write(f'<article><h2>{where}　{escape(reason)}</h2><img alt="認識対象" '
                        f'src="data:image/png;base64,{preview}"><pre>{escape(text)}</pre></article>')
            f.write("</body></html>")
    return [r["page"] for r in ranked]
