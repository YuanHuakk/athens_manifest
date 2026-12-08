#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Record the source revisions and Athens patches used for a release build."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from patch_series import git

ROOT = Path(__file__).resolve().parents[1]
EVOX_OTA_NAME = re.compile(r"EvolutionX-(\d+\.\d+)-\d{8}-athens-(.+)\.zip")
PIXELOS_OTA_NAME = re.compile(r"PixelOS_athens-(\d+\.\d+)-.+\.zip")
BUILD_VARIABLES = (
    "TARGET_PRODUCT",
    "TARGET_RELEASE",
    "TARGET_BUILD_VARIANT",
    "WITH_GAPPS",
    "WITH_GMS",
    "EVO_BUILD_TYPE",
    "PIXEL_BUILD_TYPE",
    "ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD",
    "ATHENS_WLAN_READBACK_TEST_BUILD",
    "ATHENS_MIVK_TEST_BUILD",
    "ATHENS_FREEFORM_BUILD",
    "ATHENS_APTX_ADAPTIVE_TEST_BUILD",
    "ATHENS_STOCK_NFC_BUILD",
)


def ota_prefix(name: str) -> str | None:
    if evox := EVOX_OTA_NAME.fullmatch(name):
        return f"EvolutionX_athens-{evox[1]}-{evox[2]}"
    if pixelos := PIXELOS_OTA_NAME.fullmatch(name):
        return f"PixelOS_athens-{pixelos[1]}-UNOFFICIAL"
    return None


def snapshot_path(ota: Path) -> Path:
    return ota.with_suffix(".sources.tar.gz")


def file_sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def json_bytes(value) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def source_files(tree: Path) -> dict[str, bytes]:
    manifest = subprocess.check_output(["repo", "manifest", "-r", "-o", "-"], cwd=tree)
    projects = ET.fromstring(manifest).findall(".//project")
    if not projects or any(
        not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", project.get("revision", ""))
        for project in projects
    ):
        raise ValueError("Expected a Repo manifest with explicit project commit IDs")

    files = {"release.xml": manifest}
    paths = git(
        ROOT,
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        "--",
        "default.xml",
        "device-tree.json",
        "uapi-sources.json",
        "patches",
    )
    for name in paths.split(b"\0"):
        if name:
            relative = os.fsdecode(name)
            path = ROOT / relative
            if path.is_file():
                if not path.resolve().is_relative_to(ROOT):
                    raise ValueError(
                        f"Snapshot input points outside the repository: {relative}"
                    )
                files[f"athens_manifest/{relative}"] = path.read_bytes()

    files["build.json"] = json_bytes(
        {
            "athens_manifest_commit": git(ROOT, "rev-parse", "HEAD").decode().strip(),
            "athens_manifest_dirty": bool(
                git(ROOT, "--no-optional-locks", "status", "--porcelain")
            ),
            "build_variables": {
                name: os.environ[name] for name in BUILD_VARIABLES if name in os.environ
            },
        }
    )
    return files


def fingerprints(files: dict[str, bytes]) -> dict[str, str]:
    return {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}


def file_state(path: Path) -> list[int]:
    info = path.stat()
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def ota_outputs(product_out: Path) -> dict[str, list[int]]:
    return {
        path.name: file_state(path)
        for path in product_out.glob("*.zip")
        if ota_prefix(path.name) and path.is_file()
    }


def prepare(tree: Path, product_out: Path, state: Path) -> None:
    state.write_bytes(
        json_bytes(
            {
                "sources": fingerprints(source_files(tree)),
                "outputs": ota_outputs(product_out),
            }
        )
    )


def finish(tree: Path, product_out: Path, state: Path) -> Path:
    recorded = json.loads(state.read_bytes())
    files = source_files(tree)
    if fingerprints(files) != recorded["sources"]:
        raise ValueError(
            "Source revisions or Athens build inputs changed during the build"
        )

    changed = {
        name: stats
        for name, stats in ota_outputs(product_out).items()
        if stats != recorded["outputs"].get(name)
    }
    if len(changed) != 1:
        raise ValueError(f"Expected one newly built Athens OTA, found {len(changed)}")
    name, stats = next(iter(changed.items()))
    ota = product_out / name
    files["ota.json"] = json_bytes(
        {"name": name, "sha256": file_sha256(ota), "size": ota.stat().st_size}
    )

    destination = snapshot_path(ota)
    with tempfile.TemporaryDirectory(
        prefix=".release-sources-", dir=product_out
    ) as tmp:
        pending = Path(tmp) / destination.name
        with tarfile.open(pending, "w:gz") as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
        if file_state(ota) != stats:
            raise ValueError(
                f"OTA changed while recording its source snapshot: {ota.name}"
            )
        pending.replace(destination)
    return destination


def ota_record(snapshot: bytes) -> dict[str, str | int]:
    try:
        with tarfile.open(fileobj=io.BytesIO(snapshot), mode="r:gz") as archive:
            info = archive.getmember("ota.json")
            if not info.isfile():
                raise ValueError("Expected ota.json to be a regular file")
            with archive.extractfile(info) as file:
                record = json.load(file)
    except (EOFError, KeyError, OSError, ValueError, tarfile.TarError) as error:
        raise ValueError("Invalid source snapshot: cannot read ota.json") from error
    if (
        not isinstance(record, dict)
        or not isinstance(record.get("name"), str)
        or type(record.get("size")) is not int
        or record["size"] < 0
        or not isinstance(record.get("sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
    ):
        raise ValueError("Invalid OTA identity in source snapshot")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "finish"))
    parser.add_argument("tree", type=Path)
    parser.add_argument("product_out", type=Path)
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    try:
        if args.phase == "prepare":
            prepare(args.tree, args.product_out, args.state)
        else:
            snapshot = finish(args.tree, args.product_out, args.state)
            print(f"Release source snapshot: {snapshot}")
    except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
