#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
mod=/data/adb/modules/athens_r5_location
[ ! -e "$mod/skip_mount" ] || exit 0
case "$(cat "$mod/state")" in first_boot|pending) ;; *) exit 0 ;; esac
. "$mod/common.sh" || exit 1
[ -s "$qti_apk" ] && [ -s "$polaris_apk" ] && [ -x /system_ext/bin/loc_sys_service ] ||
    exit 1
# Only publish missing 406 defaults in memory. Never write persistent storage.
for key in persist.sys.gps.polaris persist.sys.gps.fence; do
    [ -n "$(getprop "$key")" ] || "$ksud" resetprop -n "$key" true || exit 1
done
