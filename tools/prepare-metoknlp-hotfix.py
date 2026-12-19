#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Package the built Athens location and geocoding modules for Infinity X R5."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


STOCK_SHA256 = "3844b692c60afb7a59b14e2312d65ed67477236acc75176956b867f3a1e7596b"
# Both R5 variants use the same overlay. The stock APK alone also matches v1.1.
R5_OVERLAY_SHA256 = "419988650137a233575b5ab3412c856b4896af1b35cf733fdef89f2e61fc5d66"
APK = "priv-app/MetokNLP/MetokNLP.apk"
OVERLAY = "overlay/AthensMetokOverlay.apk"
FILES = (
    APK,
    OVERLAY,
    "etc/permissions/privapp-permissions-athens-metoknlp.xml",
    "etc/default-permissions/default-permissions-athens-metoknlp.xml",
)

MODULE_PROP = """\
id=athens_metoknlp
name=Athens Infinity X R5 MetokNLP
version=1.2
versionCode=3
author=Athens
description=Xiaomi 406 network and fused location, address search and reverse geocoding after first unlock. May send cell, Wi-Fi, location and search data to Xiaomi and its providers. Disable and reboot to restore ROM providers. A copy of the APK remains in /data/app.
"""

CUSTOMIZE = """\
[ "$KSU" = true ] || abort "! Requires KernelSU."
[ "$(getprop ro.product.device)" = athens ] && [ "$(getprop ro.build.version.sdk)" = 37 ] ||
    abort "! Requires Athens on Android 17."
[ "$(getprop ro.vendor.build.version.incremental)" = OS4.0.6.0.XPICN ] ||
    abort "! Requires the Athens 406 vendor firmware."
# Android still checks for a direct-boot-aware fused service at startup.
[ -s "/system/priv-app/FusedLocation/FusedLocation.apk" ] &&
    [ -s "/system/framework/com.android.location.provider.jar" ] ||
    abort "! Missing FusedLocation or its shared library."
framework=$(sha256sum "/system/framework/framework-res.apk") || abort "! Missing framework."
case "${framework%% *}" in
    fe94ba53505f0f110d2d58551d79f6e5a1cce030593db238a99ea0954b2a3544) ;; # GApps
    69bf0239ba1dca995a932425a9958d947fcf43cbeb5e905060a07b86a149781f) ;; # Vanilla
    *) abort "! Requires an Infinity X R5 framework." ;;
esac
m=/data/adb/metamodule
[ -d "$m" ] && [ ! -e "$m/disable" ] && [ ! -e "$m/remove" ] ||
    abort "! Enable a KernelSU system mounting metamodule first."

pkg=com.xiaomi.metoknlp
apk="$MODPATH/system/product/@APK@"
digest=$(sha256sum "$apk") || abort "! Missing MetokNLP."
[ "${digest%% *}" = "@SHA256@" ] || abort "! MetokNLP does not match stock 406."
current=$(cmd package path --user 0 "$pkg" || true)
if [ -n "$current" ]; then
    [ -f "/data/adb/modules/athens_metoknlp/module.prop" ] ||
        abort "! This device already has a location package named $pkg."
    existing=$(sha256sum "${current#package:}") || abort "! Cannot verify the existing APK."
    [ "${existing%% *}" = "${digest%% *}" ] || abort "! Refusing to replace a different APK."
fi

# Hybrid mounts can be hidden in app processes. Stage the identical signed APK in
# /data/app before boot so its resources remain available after the system scan.
ui_print "- Staging the stock Xiaomi provider for user 0."
ui_print "- Network and fused location and geocoding require first unlock."
ui_print "- Xiaomi and its providers may receive Wi-Fi, cell, position and search data."
size=$(stat -c %s "$apk") || abort "! Cannot read APK size."
cat "$apk" | cmd package install -r --user 0 -S "$size" ||
    abort "! Cannot stage the signed APK."
# A module install does not trigger Android's OTA default-permission pass.
# Preserve user decisions on subsequent installs.
if [ -z "$current" ]; then
    for p in ACCESS_COARSE_LOCATION ACCESS_FINE_LOCATION ACCESS_BACKGROUND_LOCATION; do
        cmd package grant --user 0 "$pkg" "android.permission.$p" ||
            abort "! Cannot grant $p."
    done
fi
ui_print "- Reboot to activate. Disable and reboot to restore the ROM providers."
ui_print "- The user APK in /data/app remains after disabling the module."
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_out", type=Path, help="ANDROID_PRODUCT_OUT for Athens")
    parser.add_argument("output", type=Path, help="New KernelSU ZIP file")
    args = parser.parse_args()

    product = args.product_out / "product"
    files = {name: (product / name).read_bytes() for name in FILES}
    if hashlib.sha256(files[APK]).hexdigest() != STOCK_SHA256:
        parser.error("Expected the original signed 406 MetokNLP APK")
    if hashlib.sha256(files[OVERLAY]).hexdigest() != R5_OVERLAY_SHA256:
        parser.error("Expected the R5 overlay routing network, fused and geocoder to MetokNLP")
    installer = CUSTOMIZE.replace("@APK@", APK).replace("@SHA256@", STOCK_SHA256)
    entries = {"module.prop": MODULE_PROP.encode(), "customize.sh": installer.encode()}
    entries.update({f"system/product/{name}": data for name, data in files.items()})
    with ZipFile(args.output, "x") as archive:
        for name, data in entries.items():
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)


if __name__ == "__main__":
    main()
