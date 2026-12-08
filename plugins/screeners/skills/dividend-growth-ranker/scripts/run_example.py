#!/usr/bin/env python3
"""Run the bundled fictional G1 example from any working directory."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from screen_dividend_growth import main as screen_main


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("reports"), help="Output directory")
    args = parser.parse_args(argv)
    fixture = Path(__file__).resolve().parents[1] / "assets" / "example_snapshot.json"
    return screen_main(["--input-json", str(fixture), "--output-dir", str(args.output_dir)])


if __name__ == "__main__":
    sys.exit(main())
