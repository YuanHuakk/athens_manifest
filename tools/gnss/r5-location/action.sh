#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
mod=/data/adb/modules/athens_r5_location
. "$mod/common.sh" || exit 1
show_package() {
    if same_data_apk "$1" "$2" &&
            cmd package list packages -s --user 0 "$1" | grep -Fxq "package:$1"; then
        echo "系统应用，副本匹配"
    else
        echo "待核对"
    fi
}

boot_exit_ok() {
    pattern="init: Service 'loc_sys_service'.*exited with status 0 oneshot"
    dmesg 2>/dev/null | grep -q "$pattern" && return 0
    # The kernel ring rolls over quickly. Only use KernelSU's current boot log.
    log=/data/adb/ksu/log/dmesg.log
    [ -r "$log" ] && read -r uptime _ < /proc/uptime || return 1
    written=$(stat -c %Y "$log") || return 1
    now=$(date +%s) || return 1
    [ "$written" -ge "$((now - ${uptime%%.*}))" ] && [ "$written" -le "$now" ] &&
        grep -q "$pattern" "$log"
}

echo "Athens R5 · 高通定位与小米围栏"
echo "模块状态  $(cat "$mod/state")"
echo "高通定位  $(show_package "$qti" "$mod/system$qti_apk")"
echo "Polaris   $(show_package "$polaris" "$mod/system$polaris_apk")"
case "$(getprop init.svc.loc_sys_service)" in
    stopped)
        # The 406 daemon can report an internal error even when it exits with 0.
        result=$(getprop vendor.sys.location.loc_sys_daemon_result)
        if [ -n "$result" ] && [ "$result" != 0 ]; then
            echo "高通开机任务  返回异常 $result"
        elif boot_exit_ok; then
            echo "高通开机任务  已正常退出"
        else
            echo "高通开机任务  已停止，退出码未知"
        fi ;;
    running) echo "高通开机任务  执行中" ;;
    *) echo "高通开机任务  未确认" ;;
esac
if dumpsys -t 4 activity services "$qti" 2>/dev/null | grep -q 'ServiceRecord{.*com.qualcomm.location/\.LocationService '; then
    echo "高通定位服务  已启动"
else
    echo "高通定位服务  未确认"
fi
if cmd package query-services --components --user 0 -a "$qti.izat.IzatService" -p "$qti" 2>/dev/null |
        grep -Fxq "$qti/.izat.IzatService"; then
    echo "IZat 接口     已注册"
else
    echo "IZat 接口     未确认"
fi
echo "高通 XTRA     $(getprop init.svc.xtra-daemon unknown)"
echo "围栏配置  $(getprop persist.sys.gps.polaris unset) / $(getprop persist.sys.gps.fence unset)"
echo "此页只核对安装状态。卫星数据请查看 GNSS 模块。"
