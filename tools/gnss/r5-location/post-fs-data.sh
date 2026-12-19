#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
mod=/data/adb/modules/athens_r5_location
. "$mod/common.sh" || exit 1
# Skip the overlay after a failed boot or ROM change. Do not mask ROM files.
case "$(cat "$mod/state" 2>/dev/null)" in
    installed|waiting_unlock) next=first_boot ;;
    ready) next=pending ;;
    *) next=skipped ;;
esac
if [ "$next" = skipped ] || ! is_r5 || [ -e "$qti_apk" ] || [ -e "$polaris_apk" ] ||
        [ -e /system_ext/bin/loc_sys_service ]; then
    touch "$mod/skip_mount"
    echo skipped > "$mod/state"
    exit 0
fi
echo "$next" > "$mod/state"
