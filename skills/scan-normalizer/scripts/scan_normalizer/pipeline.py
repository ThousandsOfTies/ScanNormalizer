"""End-to-end normalization pipeline."""

from __future__ import annotations

import csv
import os
import threading
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Callable

import numpy as np

from . import collect, dewarp, enhance, pdfbuild
from .config import Settings
from .imageutil import copy_as_jpeg

LogFn = Callable[[str], None]
ProgressFn = Callable[[str, int, int], None]


class Cancelled(Exception):
    pass


def _run_parallel(func, tasks, workers, label, progress: ProgressFn, cancel: threading.Event):
    results = [None] * len(tasks)
    progress(label, 0, len(tasks))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(func, *t): i for i, t in enumerate(tasks)}
        done = 0
        try:
            for f in as_completed(futs):
                if cancel.is_set():
                    raise Cancelled()
                results[futs[f]] = f.result()
                done += 1
                progress(label, done, len(tasks))
        except BaseException:
            ex.shutdown(wait=False, cancel_futures=True)
            raise
    return results


def validate(s: Settings) -> list[str]:
    errors = []
    if not s.source_dir or not os.path.isdir(s.source_dir):
        errors.append(f"source_dir not found: {s.source_dir}")
    if s.front_dir and not os.path.isdir(s.front_dir):
        errors.append(f"front_dir not found: {s.front_dir}")
    if not s.output_dir:
        errors.append("output_dir is required.")
    if s.crisp_mode not in ("off", *enhance.PRESETS):
        errors.append(f"invalid crisp_mode: {s.crisp_mode}")
    return errors


def _sample_pages(pages: list[tuple[str, str]], count: int) -> list[tuple[str, str]]:
    if count <= 0 or count >= len(pages):
        return pages
    idxs = sorted(set(int(round(i)) for i in np.linspace(0, len(pages) - 1, count)))
    return [pages[i] for i in idxs]


def run(s: Settings, log: LogFn, progress: ProgressFn, cancel: threading.Event | None = None) -> dict:
    cancel = cancel or threading.Event()
    errors = validate(s)
    if errors:
        raise ValueError("\n".join(errors))

    t_start = time.perf_counter()
    out = os.path.abspath(s.output_dir)
    os.makedirs(out, exist_ok=True)
    s.to_json(os.path.join(out, "settings_used.json"))
    log_file = open(os.path.join(out, "process_log.txt"), "a", encoding="utf-8")

    def L(msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        log(line)
        log_file.write(line + "\n")
        log_file.flush()

    workers = s.resolved_workers()
    result = {"pdfs": [], "flagged": []}
    try:
        pages = collect.plan_pages(s.front_dir, s.source_dir, out, include_avif=s.include_avif)
        if not pages:
            raise ValueError("No images found in source_dir / front_dir.")
        total_found = len(pages)
        if s.preview_count > 0:
            pages = _sample_pages(pages, s.preview_count)
            L(f"Preview mode: sampled {len(pages)} of {total_found} pages.")

        n_front = sum(1 for _, sec in pages if sec == "front")
        L(f"Collecting {len(pages)} pages (front={n_front}, body={len(pages) - n_front}), workers={workers}")
        width = max(4, len(str(len(pages))))
        names = [f"{i + 1:0{width}d}.jpg" for i in range(len(pages))]
        d1 = os.path.join(out, "01_collected")
        os.makedirs(d1, exist_ok=True)
        progress("1/4 collect", 0, len(pages))
        for i, ((src, _), name) in enumerate(zip(pages, names)):
            if cancel.is_set():
                raise Cancelled()
            copy_as_jpeg(src, os.path.join(d1, name), s.jpeg_quality)
            progress("1/4 collect", i + 1, len(pages))
        collect.write_mapping(
            os.path.join(d1, "_mapping.csv"),
            [(n, sec, p) for n, (p, sec) in zip(names, pages)],
        )
        L(f"Collected -> {d1}")
        cur = d1

        if s.do_dewarp:
            d2 = os.path.join(out, "02_dewarped")
            os.makedirs(d2, exist_ok=True)
            stats = _run_parallel(
                dewarp.process_page,
                [(os.path.join(cur, n), os.path.join(d2, n), s.jpeg_quality) for n in names],
                workers, "2/4 dewarp", progress, cancel,
            )
            with open(os.path.join(d2, "_dewarp_stats.csv"), "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(stats[0].keys()))
                w.writeheader()
                w.writerows(stats)
            counts = {}
            for st in stats:
                counts[st["status"]] = counts.get(st["status"], 0) + 1
            L(f"Dewarp done: {counts}")
            flagged = [st["name"] for st in stats if st["rms_after"] > 4.5]
            result["flagged"] = flagged
            if flagged:
                L(f"FLAGGED (rms_after > 4.5, visually check): {', '.join(flagged[:20])}")
            cur = d2
        else:
            L("Dewarp: skipped")

        if s.crisp_mode != "off":
            d3 = os.path.join(out, "03_crisp")
            os.makedirs(d3, exist_ok=True)
            res = _run_parallel(
                enhance.process_page,
                [(os.path.join(cur, n), os.path.join(d3, n), s.crisp_mode, s.jpeg_quality) for n in names],
                workers, "3/4 crisp", progress, cancel,
            )
            counts = {}
            for r in res:
                counts[r] = counts.get(r, 0) + 1
            L(f"Crisp ({s.crisp_mode}) done: {counts}")
            cur = d3
        else:
            L("Crisp: skipped")

        if (s.make_single_pdf or s.make_spread_pdf) and s.preview_count == 0:
            encoded = _run_parallel(
                pdfbuild.encode_page,
                [(os.path.join(cur, n), s.pdf_dpi, s.pdf_gray_levels, s.page_width_mm, s.color_jpeg_quality)
                 for n in names],
                workers, "4/4 pdf-encode", progress, cancel,
            )
            base = s.pdf_basename.strip() or "book"
            if s.make_single_pdf:
                p = os.path.join(out, f"{base}_single.pdf")
                n = pdfbuild.build_single_pdf(encoded, p, s.page_width_mm, s.pdf_title, s.pdf_author)
                L(f"Single PDF: {p} ({n} pages, {os.path.getsize(p) / 1048576:.2f} MB)")
                result["pdfs"].append(p)
            if s.make_spread_pdf:
                p = os.path.join(out, f"{base}_2in1.pdf")
                n = pdfbuild.build_spread_pdf(
                    encoded, p, s.page_width_mm,
                    start_right=s.spread_start_right,
                    rtl=s.spread_rtl,
                    title=s.pdf_title,
                    author=s.pdf_author,
                )
                L(f"Spread 2in1 PDF: {p} ({n} spreads, {os.path.getsize(p) / 1048576:.2f} MB)")
                result["pdfs"].append(p)

        L(f"ALL DONE ({time.perf_counter() - t_start:.1f}s)")
        result["final_dir"] = cur
        return result
    except Cancelled:
        L("Cancelled.")
        raise
    finally:
        log_file.close()
