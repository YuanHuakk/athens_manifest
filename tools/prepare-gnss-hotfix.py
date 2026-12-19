#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the R5 GNSS diagnostic upgrade from the released v1.0.1 KernelSU ZIP."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

BASE_SHA256 = "ea1edd32ffd090983421521b2b7e84d7061b68dcbe08fd8ccd4fbbecad8b953b"
VERSION = "1.1"
SOURCE = Path(__file__).resolve().parent / "gnss"


def build_status(args):
    root = args.android_root
    libs = args.system_lib or root / "out/target/product/athens/system/lib64"
    with tempfile.TemporaryDirectory(prefix="gnss-status-") as tmp:
        binary = Path(tmp) / "gnss-status"
        subprocess.run([
            args.clang, "--target=aarch64-linux-android35", f"--sysroot={args.sysroot}",
            "-isystem", root / "frameworks/native/libs/binder/ndk/include_platform",
            "-I", root / "external/sqlite/dist/sqlite-default",
            "-fPIE", "-pie", "-Os", "-D_FORTIFY_SOURCE=2", "-fstack-protector-strong",
            "-Wl,-z,max-page-size=16384,-z,now,-z,relro,--strip-all", "-Wall", "-Wextra", "-Werror",
            SOURCE / "gnss-status.c", libs / "libbinder_ndk.so", libs / "libsqlite.so",
            "-o", binary,
        ], check=True)
        return binary.read_bytes()


def installer(original):
    # When updating in place, the active framework already has our exact GNSS payload.
    # Verify the underlying audio module independently before allowing that case.
    guard = "is_audio_base || abort"
    if original.count(guard) != 1:
        raise ValueError("Missing R5 audio compatibility check")
    return original.replace(guard, """is_audio_base || {
    is_gnss_build "$framework" && (framework="$audio/system/framework"; is_audio_base)
} || abort""").replace(
        'for entry in post-mount.sh',
        'set_perm "$MODPATH/gnss-status" 0 0 0700 || abort "! Invalid diagnostic helper mode."\n'
        'for entry in post-mount.sh',
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="InfinityX_athens-R5-GNSS-KernelSU-v1.0.1.zip")
    parser.add_argument("output", type=Path, help="New ZIP, never overwritten")
    parser.add_argument("--android-root", type=Path, required=True, help="Android 17 source tree")
    parser.add_argument("--sysroot", type=Path, required=True, help="Android NDK sysroot with API 35")
    parser.add_argument("--clang", default="clang", help="Android-compatible Clang driver")
    parser.add_argument("--system-lib", type=Path, help="R5 SYSTEM/lib64, defaults to the Athens build")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    with args.base.open("rb") as base:
        if hashlib.file_digest(base, "sha256").hexdigest() != BASE_SHA256:
            parser.error("Expected the original R5 GNSS v1.0.1 ZIP")
        with ZipFile(base) as z:
            files = {item.filename: z.read(item) for item in z.infolist()}
            modes = {item.filename: item.external_attr >> 16 for item in z.infolist()}

    prop = files["module.prop"].decode().splitlines()
    updates = {
        "version": VERSION,
        "versionCode": "3",
        "description": "仅用于 R5 GApps 和原生音效模块。点击操作查看卫星定位、星历来源、预测数据年龄、"
                       "XTRA 下载时间和系统辅助网络统计。按需读取，不主动定位。",
    }
    files["module.prop"] = "".join(
        f"{key}={updates.get(key, value)}\n" for key, value in (line.split("=", 1) for line in prop)
    ).encode()
    files["action.sh"] = (SOURCE / "action.sh").read_text().replace("@VERSION@", VERSION).encode()
    files["customize.sh"] = installer(files["customize.sh"].decode()).encode()
    files["gnss-status"] = build_status(args)
    modes["gnss-status"] = 0o100700
    for name in ("action.sh", "customize.sh"):
        subprocess.run(["sh", "-n"], input=files[name], check=True)

    with ZipFile(args.output, "x") as z:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = modes[name] << 16
            z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(args.output) as z:
        if set(z.namelist()) != set(files) or any(z.read(k) != v for k, v in files.items()):
            raise ValueError("GNSS package verification failed")
    print(hashlib.sha256(args.output.read_bytes()).hexdigest(), args.output)


if __name__ == "__main__":
    main()
