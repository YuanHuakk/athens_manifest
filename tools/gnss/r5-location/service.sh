#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
mod=/data/adb/modules/athens_r5_location
[ ! -e "$mod/skip_mount" ] || exit 0
state=$(cat "$mod/state")
case "$state" in first_boot|pending) ;; *) exit 0 ;; esac
. "$mod/common.sh" || exit 1
fail() {
    echo "$1" > "$mod/state"
    exit 1
}

# The package list can be available before PackageInstaller is ready on R5.
ticks=0
while [ "$(getprop sys.boot_completed)" != 1 ]; do
    ticks=$((ticks + 1))
    [ "$ticks" -lt 150 ] || fail boot_timeout
    sleep 2
done
for pkg in "$qti" "$polaris"; do
    cmd package list packages -s --user 0 "$pkg" | grep -Fxq "package:$pkg" ||
        fail not_system
done
same_data_apk "$qti" "$mod/system$qti_apk" || fail qti_mismatch
if [ "$state" = first_boot ]; then
    # A locked phone is not a failed boot. Resume on the next boot if necessary.
    echo waiting_unlock > "$mod/state"
    ticks=0
    while [ "$(am get-started-user-state 0 2>/dev/null)" != RUNNING_UNLOCKED ]; do
        ticks=$((ticks + 1))
        [ "$ticks" -lt 300 ] || exit 0
        sleep 2
    done
    [ ! -e "$mod/disable" ] && [ ! -e "$mod/remove" ] || exit 0
    # Polaris needs a system scan before its system-UID update is permitted.
    if ! same_data_apk "$polaris" "$mod/system$polaris_apk"; then
        [ "$(cmd package path --user 0 "$polaris")" = "package:$polaris_apk" ] ||
            fail unexpected_polaris
        cmp -s "$polaris_apk" "$mod/system$polaris_apk" || fail polaris_mismatch
        install_copy "$mod/system$polaris_apk" -r || fail polaris_install
    fi
    # No launcher is provided. Only clear the initial stopped state once.
    cmd package unstop --user 0 "$qti" >/dev/null || fail qti_start
    cmd package unstop --user 0 "$polaris" >/dev/null || fail polaris_start
fi
same_data_apk "$polaris" "$mod/system$polaris_apk" || fail polaris_mismatch
echo ready > "$mod/state"
