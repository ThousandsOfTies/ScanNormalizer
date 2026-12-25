"""Local NDLOCR-Lite adapter. Cache geometry in page fractions, independent of PDF layout."""
from __future__ import annotations

import csv
from contextlib import ExitStack
import hashlib
from importlib import metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

ENGINE = "2.0.0"
BATCH = 12


def _check_engine():
    try:
        version = metadata.version("ndlocr-lite")
    except metadata.PackageNotFoundError as e:
        raise ValueError("Install requirements-ocr.txt in the Python environment used for run.py") from e
    if version != ENGINE:
        raise ValueError(f"Expected ndlocr-lite=={ENGINE}, found {version}")


def _invoke(folder, output):
    _check_engine()
    # The package exposes top-level modules named cli and ocr. Isolate them from
    # the current working directory and from the scan-normalizer entry point.
    subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", "from cli import main; main()",
                    "--sourcedir", str(folder), "--output", str(output), "--json-only",
                    "--device", "cpu"], check=True, stdout=subprocess.DEVNULL)


def _lines(data):
    w, h = data["imginfo"]["img_width"], data["imginfo"]["img_height"]
    lines = []
    for item in data["contents"][0]:
        text = item["text"].strip()
        xs, ys = zip(*item["boundingBox"])
        rect = [max(0, min(xs)/w), max(0, min(ys)/h), min(1, max(xs)/w), min(1, max(ys)/h)]
        if text and rect[0] < rect[2] and rect[1] < rect[3]:
            lines.append(dict(text=text, box=rect, vertical=str(item["isVertical"]).lower() == "true",
                              detection=float(item["confidence"])))
    return lines


def _start_worker(images, results):
    _check_engine()
    return subprocess.Popen(
        [sys.executable, "-I", "-X", "utf8", str(Path(__file__).with_name("ocr_worker.py")),
         "--sourcedir", str(images), "--output", str(results), "--json-only", "--device", "cpu"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8")


def recognize(tasks, out, progress, cancel, worker=False):
    """Yield (page, normalized region, lines) from a stream of PIL images."""
    cache = Path(out) / "_ocr_cache"
    cache.mkdir(parents=True, exist_ok=True)
    hits = 0
    count = 0
    with tempfile.TemporaryDirectory(prefix="sn-ocr-") as temp, ExitStack() as stack:
        process = None
        images = Path(temp) / "input"
        results = Path(temp) / "results"
        images.mkdir()
        pending = []

        def flush():
            nonlocal count, process
            if not pending:
                return
            if worker:
                if process is None:
                    process = stack.enter_context(_start_worker(images, results))
                process.stdin.write("run\n")
                process.stdin.flush()
                if process.stdout.readline().strip() != "done":
                    raise ValueError("OCR worker failed. Retry without --ocr-worker.")
            else:
                _invoke(images, results)
            for number, rect, name, path in pending:
                cancel()
                result = results / (name + ".json")
                lines = _lines(json.loads(result.read_text(encoding="utf8")))
                # Atomic per-page cache writes on the same volume as the destination.
                with tempfile.NamedTemporaryFile(mode="w", dir=cache, delete=False, encoding="utf8") as fp:
                    json.dump(lines, fp, ensure_ascii=False)
                    tmp = Path(fp.name)
                tmp.replace(path)
                (images / (name + ".png")).unlink()
                result.unlink()
                count += 1
                progress(count, hits)
                yield number, rect, lines
            pending.clear()

        for number, rect, image in tasks:
            cancel()
            rgb = image.convert("RGB")
            digest = hashlib.sha256(f"ndl-{ENGINE}-v1-{rgb.size}".encode())
            digest.update(rgb.tobytes())
            path = cache / (digest.hexdigest() + ".json")
            if path.is_file():
                lines = json.loads(path.read_text(encoding="utf8"))
                count += 1
                hits += 1
                progress(count, hits)
                yield number, rect, lines
                continue
            name = f"part{len(pending):04d}"
            rgb.save(images / (name + ".png"), compress_level=1)
            pending.append((number, rect, name, path))
            if len(pending) >= BATCH:
                yield from flush()
        yield from flush()


def collect_lines(tasks, out, log, cancel, worker=False):
    pages = {}
    def report(count, hits):
        if count == 1 or count % 5 == 0:
            log(f"OCR: {count} regions processed, {hits} from cache")

    for number, rect, lines in recognize(tasks, out, report, cancel, worker):
        x, y, w, h = rect
        # Cache hits may arrive before other regions on the same spread.
        region = []
        for line in lines:
            x0, y0, x1, y1 = line["box"]
            region.append({**line, "box": [x+w*x0, y+h*y0, x+w*x1, y+h*y1]})
        pages.setdefault(number, {})[rect] = region
    return pages


def image_tasks(paths):
    for i, path in enumerate(paths, 1):
        with Image.open(path) as im:
            yield i, (0, 0, 1, 1), im


def page_record(number, regions, rtl=False):
    lines = [line for key in sorted(regions, reverse=rtl) for line in regions[key]]
    return dict(page=number, status='ocr' if lines else 'empty', lines=lines,
                text="\n".join(line["text"] for line in lines))


def apply_edits(records, edits):
    """Require one unambiguous match on the named page. Never alter cached recognition."""
    by_number = {row["page"]: row for row in records}
    for edit in edits:
        number, *index, original, replacement = edit
        if number not in by_number or not isinstance(original, str) or not original.strip() or not isinstance(replacement, str):
            raise ValueError(f"Invalid correction for page {number}")
        row = by_number[number]
        lines = row["lines"]
        if index:
            pos = index[0]
            if (len(index) != 1 or type(pos) is not int or not 1 <= pos <= len(lines)
                    or lines[pos-1]["text"] != original):
                raise ValueError(f"Correction does not match page {number}, line {pos}")
            lines = [lines[pos-1]]
        if sum(line["text"].count(original) for line in lines) != 1:
            raise ValueError(f"Correction must match exactly once on OCR page {number}")
        for line in lines:
            if original in line["text"]:
                line["text"] = line["text"].replace(original, replacement)
                if not line["text"].strip() or "\n" in line["text"] or "\r" in line["text"]:
                    raise ValueError(f"Corrections must leave one nonempty line on page {number}")
                line["corrected"] = True
        row["text"] = "\n".join(line["text"] for line in row["lines"])


def read_edits(path):
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, list) or not all(isinstance(e, list) and len(e) in (3, 4) and type(e[0]) is int for e in data):
        raise ValueError("Expected [page, original, replacement] or [page, line, original, replacement] edits")
    return data


def export(records, out, name, digest=None):
    out = Path(out)
    data = dict(engine=f"ndlocr-lite {ENGINE}", coordinates="display fractions x0,y0,x1,y1", pages=records)
    if digest:
        data["source_sha256"] = digest
    (out / f"{name}_ocr.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    (out / f"{name}_ocr.txt").write_text("\n\f\n".join(r["text"] for r in records), encoding="utf8")
    with (out / f"{name}_review.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["page", "status", "characters", "low_detection_lines", "review", "priority", "reasons", "switches", "focus_line"])
        for r in records:
            low = sum(l["detection"] < 0.5 for l in r["lines"])
            writer.writerow([r["page"], r["status"], len(r["text"]), low,
                             int(bool(r.get("issues"))), r.get("priority", 0),
                             "|".join(r.get("issues", [])), r.get("switches", 0), r.get("focus_line", "")])
