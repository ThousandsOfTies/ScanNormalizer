"""ScanNormalizer CLI entry point.

Can be executed directly from any working directory without setting PYTHONPATH:
    python "<skill_dir>/scripts/run.py" --src "<body_dir>" --out "<out_dir>"
"""

import multiprocessing
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from scan_normalizer.cli import main  # noqa: E402

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
