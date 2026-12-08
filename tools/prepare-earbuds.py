#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Copy the reviewed 406 earbud SDK and JNI inputs from a stock dump."""

import argparse
import json
import os
from pathlib import Path
import runpy

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tree", type=Path, help="Android source root")
    args = parser.parse_args()
    roots = [args.tree] if args.tree else []
    if os.environ.get("ANDROID_BUILD_TOP"):
        roots.append(Path(os.environ["ANDROID_BUILD_TOP"]))
    config = Path(__file__).resolve().parents[1] / ".local/workspace.json"
    if config.is_file():
        roots.append(Path(json.loads(config.read_text())["tree"]))
    roots.extend((Path.cwd(), *args.output.resolve().parents))
    for root in roots:
        tool = root / "device/xiaomi/athens/tools/prepare-earbuds.py"
        if tool.is_file():
            runpy.run_path(str(tool))["prepare"](args.stock.resolve(), args.output.resolve())
            break
    else:
        parser.error("Supply --tree or configure the Athens workspace to locate the device tools.")
