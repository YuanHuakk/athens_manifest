#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prepare the stock camera with the tool from the selected Athens device tree."""

import argparse
from pathlib import Path
import runpy

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, required=True, help="Android source root")
    for option in ("stock-apk", "build-tools", "key", "cert", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    tool = args.tree / "device/xiaomi/athens/tools/prepare-miui-camera.py"
    runpy.run_path(str(tool), run_name="__main__")
