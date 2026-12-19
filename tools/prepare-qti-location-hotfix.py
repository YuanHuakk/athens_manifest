#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Package the signed 406 GNSS extensions for an Athens R5 GApps test boot."""

import argparse
import hashlib
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


SOURCE = Path(__file__).resolve().parent / "gnss/r5-location"
RC = "system_ext/etc/init/loc_sys_service.rc"
DAEMON = "system_ext/bin/loc_sys_service"
# Pin the verified payload, including the two platform-signed APKs. The original
# Xiaomi-signed Polaris cannot join the R5 system UID.
FILES = {
    "system/lib64/vendor.qti.gnss-V8-cpp.so":
        "ca54cdddbdf1dcfb533b40f438432b01fa121ae6ebe1e312975767b0d3c89751",
    DAEMON: "aa67db15dcaa35c498f22e19234c8052c64c61b0562bb9c1208392ef62929ce1",
    RC: "bdb98db727c2da512e5179e6aab20ad73cf53ca1fe6227f176fcf2540016adff",
    "system_ext/etc/permissions/com.qti.location.sdk.xml":
        "85a4280864126cd75b5787fdc02269fa50386c39ec98af0bade391f0bca1496d",
    "system_ext/etc/permissions/privapp-permissions-com.qualcomm.location.xml":
        "e3058daa2d28f1d6d2576b4c873d7abebceafb4e4c3edbc2f5e8ec8d8b886223",
    "system_ext/etc/permissions/privapp-permissions-com.xiaomi.polaris.xml":
        "26634c4c395d48b96dc3928ae497389e7e2d52bf4328595f552239d70af5d5f5",
    "system_ext/framework/com.qti.location.sdk.jar":
        "a9d512c5e339565b7dc14a25acd09507209e8bc7c10829330cecf7d75aa24046",
    "system_ext/priv-app/Polaris/Polaris.apk":
        "f0bb38e44005a0a31f029d68894a2417a56f56ac7a27a0b6881c790e74369982",
    "system_ext/priv-app/com.qualcomm.location/com.qualcomm.location.apk":
        "73b1bde64289ca6cd527d8b738e4837da0ee83de6f239c4afab020e233d080df",
    "vendor/etc/izat.conf":
        "53935b67f112011aa39baec2a8cdd2333ffadcd4e65959e6cc4b2ea8edb12423",
}


def module_path(path):
    if path == RC:
        # Android parsed /system_ext/etc/init before KernelSU mounts the module.
        return "initrc/loc_sys_service.rc"
    return path if path.startswith("system/") else "system/" + path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_out", type=Path, help="Validated GApps ANDROID_PRODUCT_OUT")
    parser.add_argument("output", type=Path, help="New KernelSU ZIP, never overwritten")
    args = parser.parse_args()
    entries = {}
    sums = []
    for path, digest in FILES.items():
        data = (args.product_out / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            parser.error(f"Unexpected 406 extension: {path}")
        name = module_path(path)
        entries[name] = (data, 0o755 if path == DAEMON else 0o644)
        sums.append(f"{digest}  {name}\n")
    entries["payload.sha256"] = ("".join(sums).encode(), 0o644)
    for name in ("module.prop", "customize.sh", "common.sh", "post-fs-data.sh",
                 "post-mount.sh", "service.sh", "action.sh"):
        data = (SOURCE / name).read_bytes()
        if name.endswith(".sh"):
            subprocess.run(["sh", "-n"], input=data, check=True)
        entries[name] = (data, 0o644 if name == "module.prop" else 0o755)

    with ZipFile(args.output, "x") as archive:
        for name, (data, mode) in sorted(entries.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (0o100000 | mode) << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(args.output) as archive:
        if archive.namelist() != sorted(entries) or any(
                archive.read(name) != data
                or (archive.getinfo(name).external_attr >> 16) != (0o100000 | mode)
                for name, (data, mode) in entries.items()):
            raise ValueError("ZIP verification failed")
    print(hashlib.sha256(args.output.read_bytes()).hexdigest(), args.output)


if __name__ == "__main__":
    main()
