#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Package the stock Athens IMS VT service for rooted Infinity X R5 devices."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


R5_IMS_SHA256 = "a58af6b373d5a9bfa6166d44253ba79b3331b4a0b3f8c8598995437c3a695de1"
STOCK_FILES = {
    "bin/imsvtdaemon": (
        "system/system_ext/bin/imsvtdaemon",
        0o755,
        "06b69d4cdbff2ad5e552c8631098d79d9205299c0578e065c1673bb4807e4523",
    ),
    "etc/init/imsvtdaemon.rc": (
        "initrc/imsvtdaemon.rc",
        0o644,
        "9fe5820341f02b26d35eed9cc7dc833d67ad483c4cbc3af628baf74095551ef0",
    ),
    "etc/seccomp_policy/imsvtdaemon.policy": (
        "system/system_ext/etc/seccomp_policy/imsvtdaemon.policy",
        0o644,
        "e96b6c24a249505f23e7b5114c0c37a5e88c7d07d98afeb0c2a5ebe7fd860ed8",
    ),
    "lib64/vendor.qti.ImsVtService-ndk.so": (
        "system/system_ext/lib64/vendor.qti.ImsVtService-ndk.so",
        0o644,
        "ffc28bc8228d70d376beae1b0554b6d146a29af503fa8d8900a8798dd6ab4071",
    ),
}

MODULE_PROP = """\
id=athens_r5_ims
name=Athens Infinity X R5 IMS Fix
version=1.0
versionCode=1
author=YuanHuakk
description=Restores the stock IMS VT service on Athens Infinity X R5. Requires KernelSU initrc injection and a system mounting metamodule.
"""

CUSTOMIZE = """\
[ "$KSU" = true ] || abort "! Requires KernelSU."
[ "${KSU_LATE_LOAD:-0}" != 1 ] || abort "! KernelSU late-load mode cannot inject init.rc."
/data/adb/ksu/bin/ksud initrc --help >/dev/null 2>&1 ||
    abort "! This KernelSU build does not support initrc injection."

device=$(getprop ro.product.device)
sdk=$(getprop ro.build.version.sdk)
firmware=$(getprop ro.vendor.build.version.incremental)
[ "$device" = athens ] && [ "$sdk" = 37 ] && [ "$firmware" = OS4.0.6.0.XPICN ] ||
    abort "! Requires Athens on Android 17 with HyperOS 406 vendor firmware."

ims=$(sha256sum /system_ext/priv-app/ims/ims.apk 2>/dev/null) ||
    abort "! The system Qualcomm IMS APK is missing."
[ "${ims%% *}" = @R5_IMS_SHA256@ ] || abort "! This IMS APK is not from Athens Infinity X R5."
[ ! -e /system_ext/etc/init/imsvtdaemon.rc ] || abort "! This ROM already ships the IMS VT service."

metamodule=/data/adb/metamodule
[ -d "$metamodule" ] && [ ! -e "$metamodule/disable" ] && [ ! -e "$metamodule/remove" ] ||
    abort "! Enable a KernelSU system mounting metamodule (such as meta-overlayfs) first."

set_perm "$MODPATH/system/system_ext/bin/imsvtdaemon" 0 2000 0755 u:object_r:vendor_imsvtdaemon_exec:s0 ||
    abort "! Could not label imsvtdaemon."
set_perm "$MODPATH/system/system_ext/lib64/vendor.qti.ImsVtService-ndk.so" 0 0 0644 u:object_r:system_lib_file:s0 ||
    abort "! Could not label the IMS VT Binder library."
set_perm "$MODPATH/post-fs-data.sh" 0 0 0755 || abort "! Could not set boot script permissions."

ui_print "- Athens R5 IMS fix installed. Reboot to activate it."
"""

POST_FS_DATA = """\
#!/system/bin/sh

# Leave the system-provided implementation in place after an OTA includes the fix.
if [ -f /system_ext/etc/init/imsvtdaemon.rc ]; then
    touch "${0%/*}/skip_mount"
fi
"""


def add_file(archive: ZipFile, name: str, data: bytes, mode: int) -> None:
    entry = ZipInfo(name)
    entry.create_system = 3
    entry.external_attr = (0o100000 | mode) << 16
    archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", required=True, type=Path, help="Extracted HyperOS 406 root")
    parser.add_argument("--output", required=True, type=Path, help="New KernelSU module ZIP")
    args = parser.parse_args()

    stock = args.stock / "system_ext"
    payload = []
    for path, (name, mode, expected) in STOCK_FILES.items():
        data = (stock / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            parser.error(f"{path} does not match Athens HyperOS 406")
        payload.append((name, data, mode))

    with ZipFile(args.output, "x") as archive:
        add_file(archive, "module.prop", MODULE_PROP.encode(), 0o644)
        installer = CUSTOMIZE.replace("@R5_IMS_SHA256@", R5_IMS_SHA256)
        add_file(archive, "customize.sh", installer.encode(), 0o644)
        add_file(archive, "post-fs-data.sh", POST_FS_DATA.encode(), 0o755)
        for name, data, mode in payload:
            add_file(archive, name, data, mode)


if __name__ == "__main__":
    main()
