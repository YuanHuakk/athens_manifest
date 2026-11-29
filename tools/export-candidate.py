#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Export an independent athens OTA copy named by its build timestamp."""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from release_sources import INFINITY_OTA_NAME, ota_record, snapshot_path

OTA_METADATA = "META-INF/com/android/metadata"
COPY_BUFFER_SIZE = 8 * 1024 * 1024


def copy_ota(original: BinaryIO, pending: Path, snapshot_sha256: str | None) -> None:
    original.seek(0)
    with pending.open("wb") as exported:
        if snapshot_sha256 is None:
            shutil.copyfileobj(original, exported, length=COPY_BUFFER_SIZE)
            return
        digest = hashlib.sha256()
        while chunk := original.read(COPY_BUFFER_SIZE):
            exported.write(chunk)
            digest.update(chunk)
    if digest.hexdigest() != snapshot_sha256:
        raise ValueError("Source snapshot SHA-256 does not match the OTA")


def publish_files(files: list[tuple[Path, Path]]) -> None:
    with ExitStack() as rollback:
        for _, target in files:
            with target.open("xb"):
                rollback.callback(target.unlink, missing_ok=True)
        # Install the snapshot first so the complete ZIP is the last file published.
        for pending, target in reversed(files):
            pending.replace(target)
        rollback.pop_all()


def export_candidate(
    source: Path, directory: Path, revision: str
) -> dict[str, str | int]:
    evox = re.fullmatch(r"EvolutionX-(\d+\.\d+)-\d{8}-athens-(.+)\.zip", source.name)
    pixelos = re.fullmatch(r"PixelOS_athens-(\d+\.\d+)-.+\.zip", source.name)
    infinity = INFINITY_OTA_NAME.fullmatch(source.name)
    if evox:
        prefix = f"EvolutionX_athens-{evox[1]}-{evox[2]}"
    elif pixelos:
        prefix = f"PixelOS_athens-{pixelos[1]}-UNOFFICIAL"
    elif infinity:
        prefix = f"InfinityX_athens-{infinity[1]}-{infinity[2]}-{infinity[3]}"
    else:
        raise ValueError("Expected an Evolution X, PixelOS, or Infinity X athens OTA.")
    if not re.fullmatch(r"r[1-9][0-9]*", revision):
        raise ValueError("Expected a revision of the form rN.")

    with source.open("rb") as original:
        with zipfile.ZipFile(original) as archive:
            metadata = dict(
                line.split("=", 1)
                for line in archive.read(OTA_METADATA).decode().splitlines()
                if "=" in line
            )
        if metadata.get("pre-device") != "athens" or metadata.get("ota-type") != "AB":
            raise ValueError("Expected an athens A/B OTA.")

        timestamp = datetime.fromtimestamp(
            int(metadata["post-timestamp"]), timezone.utc
        )
        incremental = metadata["post-build-incremental"]
        target = directory / f"{prefix}-{timestamp:%Y%m%d-%H%M}UTC-{revision}.zip"
        target_snapshot = snapshot_path(target)
        for path in (target, target_snapshot) if infinity else (target,):
            if os.path.lexists(path):
                raise FileExistsError(f"Release file already exists: {path}")

        source_snapshot = snapshot_path(source)
        snapshot = None
        snapshot_sha256 = None
        size = os.fstat(original.fileno()).st_size
        if infinity and os.path.lexists(source_snapshot):
            snapshot = source_snapshot.read_bytes()
            record = ota_record(snapshot)
            if record["name"] != source.name or record["size"] != size:
                raise ValueError("Source snapshot name or size does not match the OTA")
            snapshot_sha256 = record["sha256"]

        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".export-", dir=directory) as tmp:
            pending = Path(tmp) / target.name
            copy_ota(original, pending, snapshot_sha256)
            size = pending.stat().st_size
            files = [(pending, target)]
            if snapshot is not None:
                pending_snapshot = Path(tmp) / target_snapshot.name
                pending_snapshot.write_bytes(snapshot)
                files.append((pending_snapshot, target_snapshot))
            publish_files(files)

    result = {
        "artifact": str(target.resolve()),
        "size": size,
        "incremental": incremental,
        "build_time_utc": timestamp.isoformat(),
    }
    if snapshot is not None:
        result["snapshot"] = str(target_snapshot.resolve())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        result = export_candidate(args.source, args.directory, args.revision)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
