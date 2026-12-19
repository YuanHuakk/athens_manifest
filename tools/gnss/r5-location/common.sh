#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
mod=/data/adb/modules/athens_r5_location
qti=com.qualcomm.location
polaris=com.xiaomi.gnss.polaris
qti_apk=/system_ext/priv-app/com.qualcomm.location/com.qualcomm.location.apk
polaris_apk=/system_ext/priv-app/Polaris/Polaris.apk
ksud=/data/adb/ksu/bin/ksud

matches() {
    [ -s "$1" ] || return 1
    actual=$(sha256sum "$1") || return 1
    [ "${actual%% *}" = "$2" ]
}

is_r5() {
    [ "$(getprop ro.product.device)" = athens ] &&
    [ "$(getprop ro.build.version.sdk)" = 37 ] &&
    [ "$(getprop ro.vendor.build.version.incremental)" = OS4.0.6.0.XPICN ] &&
    matches /system/framework/framework-res.apk fe94ba53505f0f110d2d58551d79f6e5a1cce030593db238a99ea0954b2a3544 &&
    matches /odm/lib64/vendor.qti.gnss-V8-ndk.so b51785984cd92837f6c51ed492326b43b177899b74f5ba300aace8bf4d380011 &&
    matches /odm/lib64/vendor.qti.gnss-service.so aa28e783e72c8cf5e31158e0d7e22a753775fa672b6e4999e10dafa95a6b80b7
}

same_data_apk() {
    path=$(cmd package path --user 0 "$1" 2>/dev/null) || return 1
    case "$path" in
        package:/data/app/*/base.apk) cmp -s "${path#package:}" "$2" ;;
        *) return 1 ;;
    esac
}

install_copy() {
    size=$(stat -c %s "$1") || return 1
    cat "$1" | cmd package install "$2" --user 0 -S "$size"
}
