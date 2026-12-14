"""Step 1: Recursively collect images in natural numeric order and record mapping."""

from __future__ import annotations

import csv
import os
import re

BASE_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


def natural_key(text: str) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text)]


def list_images(root: str, exclude_dirs: tuple[str, ...] = (), include_avif: bool = False) -> list[str]:
    if not root or not os.path.isdir(root):
        return []
    exts = BASE_IMAGE_EXTS | ({".avif"} if include_avif else set())
    excl = {os.path.normcase(os.path.abspath(d)) for d in exclude_dirs if d}
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if os.path.normcase(os.path.abspath(os.path.join(dirpath, d))) not in excl
        ]
        for fn in filenames:
            if os.path.splitext(fn)[1].lower() in exts:
                found.append(os.path.join(dirpath, fn))

    def sort_key(path: str):
        rel = os.path.relpath(path, root)
        parts = rel.replace("\\", "/").split("/")
        return [
            natural_key(os.path.splitext(p)[0] if i == len(parts) - 1 else p)
            for i, p in enumerate(parts)
        ]

    return sorted(found, key=sort_key)


def plan_pages(
    front_dir: str,
    source_dir: str,
    output_dir: str,
    include_avif: bool = False,
) -> list[tuple[str, str]]:
    exclude = (output_dir,)
    pages = [(p, "front") for p in list_images(front_dir, exclude, include_avif=include_avif)]
    pages += [(p, "body") for p in list_images(source_dir, exclude, include_avif=include_avif)]
    return pages


def write_mapping(path: str, rows: list[tuple[str, str, str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["new_name", "section", "original_path"])
        w.writerows(rows)
