#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
[ "$KSU" = true ] && [ "${KSU_LATE_LOAD:-0}" != 1 ] ||
    abort "! Requires KernelSU early loading."
. "$MODPATH/common.sh" || abort "! Missing checks."
is_r5 || abort "! Requires Athens R5 GApps with the 406 GNSS HAL."
"$ksud" initrc --help >/dev/null 2>&1 || abort "! KernelSU initrc support required."
[ -d /data/adb/metamodule ] && [ ! -e /data/adb/metamodule/disable ] &&
    [ ! -e /data/adb/metamodule/remove ] || abort "! Missing active mount metamodule."
[ -z "$(getprop ro.gps.loc_sys_service.skip)" ] || abort "! ROM skips loc_sys_service."
grep -q 'name=com.qualcomm.location .*domain=vendor_location_app ' \
    /system_ext/etc/selinux/system_ext_seapp_contexts &&
    grep -q '/bin/loc_sys_service u:object_r:vendor_locservice_exec:' \
    /system_ext/etc/selinux/system_ext_file_contexts || abort "! Missing R5 SELinux labels."
(cd "$MODPATH" && sha256sum -c payload.sha256 >/dev/null) || abort "! Bad payload."
while read -r digest file; do
    case "$file" in
        initrc/*) destination=/system_ext/etc/init/loc_sys_service.rc ;;
        system/system_ext/*|system/vendor/*) destination=${file#system} ;;
        *) destination=/$file ;;
    esac
    [ ! -e "$destination" ] && [ ! -L "$destination" ] ||
        abort "! Already present: $destination"
done < "$MODPATH/payload.sha256"
for app in "$qti" "$polaris"; do
    packages=$(cmd package list packages -u "$app") || abort "! Cannot query packages."
    [ -z "$packages" ] || abort "! $app already installed. Refusing to replace it."
done
for script in post-fs-data.sh post-mount.sh service.sh action.sh; do
    set_perm "$MODPATH/$script" 0 0 0755 || abort "! Cannot prepare scripts."
done
set_perm "$MODPATH/system/system_ext/bin/loc_sys_service" 0 2000 0755 \
    u:object_r:vendor_locservice_exec:s0 || abort "! Invalid daemon label."
set_perm "$MODPATH/system/lib64/vendor.qti.gnss-V8-cpp.so" 0 0 0644 \
    u:object_r:system_lib_file:s0 || abort "! Invalid GNSS library label."
set_perm "$MODPATH/system/vendor/etc/izat.conf" 0 0 0644 \
    u:object_r:vendor_configs_file:s0 || abort "! Invalid IZat configuration label."
echo installed > "$MODPATH/state" || abort "! Cannot initialize state."

# Hybrid Mount does not expose the system overlay in application processes.
# Preinstall the identical APK before PackageManager marks it persistent.
ui_print "- 将安装高通定位副本。Polaris 在首次启动识别为系统应用后更新。"
ui_print "- 使用定位时可能联网。停用并重启后请一并移除两份测试 APK。"
install_copy "$MODPATH/system$qti_apk" -R || abort "! Cannot stage Qualcomm Location."
same_data_apk "$qti" "$MODPATH/system$qti_apk" ||
    abort "! Staged Qualcomm APK differs. Inspect the new installation before rebooting."
ui_print "- 安装完成，请重启。保留原有 GNSS、音效和 MetokNLP 模块。"
