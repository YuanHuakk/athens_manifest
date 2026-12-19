#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Do not run a full location dump or request a fix.
mod=/data/adb/modules/athens_r5_gnss
bb=/data/adb/ksu/bin/busybox
state=unknown
read -r state < "$mod/state" || state=unknown
xtra=$(/system/bin/getprop init.svc.xtra-daemon 2>/dev/null)

snapshot() {
    [ "$state" = ready ] || return 0
    stats=$(/system/bin/dumpsys -t 5 location --athens-gnss 2>/dev/null |
        "$bb" awk '/^Athens (GPS mock=|SUPL policy=|AGPS network |PSDS supported=|GNSS )/')
    printf '%s\n' "$stats"
    case "$stats" in
        *"Athens GPS mock=false"*"Athens SUPL policy="*)
            if [ -x "$mod/gnss-status" ]; then
                "$mod/gnss-status" || {
                    [ "$?" = 124 ] && printf '%s\n' "HAL chip=timeout"
                }
            fi ;;
    esac
}

report=$(snapshot 2>/dev/null | "$bb" awk -v state="$state" -v xtra="$xtra" '
function yesno(x) {return x=="true" ? "开" : (x=="false" ? "关" : "未知")}
function countof(x) {return x ~ /^[0-9]+$/ ? x : "—"}
function age(m,    hours,minutes) {
    if (m !~ /^[0-9]+$/) return "未知"
    if (m+0 < 1) return "不足1分"
    if (m+0 < 60) return m "分"
    hours=int(m/60)
    minutes=m%60
    if (hours >= 72) return int(hours/24) "天" (hours%24 ? hours%24 "小时" : "")
    return hours "小时" (minutes ? minutes "分" : "")
}
function download(key,    stamp) {
    stamp=d[key]
    if (stamp !~ /^[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]$/) return "暂无有效记录"
    sub(/T/, " ", stamp)
    return stamp "  " age(d[key "Age"]) "前"
}
function cache(    total,span) {
    if (d["chip"]=="timeout") {print "芯片星历  查询超时"; return}
    if (d["chip"]=="invalid") {print "芯片星历  数据格式不兼容"; return}
    if (d["chip"]=="empty") {print "芯片星历  暂无记录"; return}
    if (d["chip"]!="ok") {print "芯片星历  暂时无法读取"; return}
    total=d["broadcast"]+d["normal"]+d["extended"]+d["other"]
    if (total>0) {
        print "芯片星历缓存  " total " 颗"
        print "卫星广播  " countof(d["broadcast"]) "    其他  " countof(d["other"])
        print "服务器  短期 " countof(d["normal"]) "    长期 " countof(d["extended"])
    } else {
        print "芯片暂未报告星历"
    }
    print "服务器预测可用  " countof(d["predicted"]) " 颗"
    if (d["predicted"]+0>0) {
        span=age(d["youngest"])
        if (span!=age(d["oldest"])) span=span " 至 " age(d["oldest"])
        print "预测数据年龄  " span
    }
}
/^(Athens |HAL |XTRA )/ {
    gsub(/[][ ,]/, " ")
    for (i=2; i<=NF; ++i)
        if (split($i, kv, "=")==2) d[kv[1]]=kv[2]
}
END {
    status["ready"]="已就绪"
    status["installed"]="等待加载"
    status["pending"]="启动中"
    status["incompatible"]="版本不匹配"
    status["mount_failed"]="挂载失败"
    print "Athens R5 GNSS  ·  @VERSION@    " (state in status ? status[state] : "未知")
    p=d["policy"]
    if (p=="") {
        print "未读到 GNSS 诊断，请检查模块状态"
        exit
    }
    policy["DOMESTIC"]="千寻（已选择）"
    policy["EMERGENCY"]="紧急定位配置"
    policy["DISABLED"]="增强或千寻开关已关"
    policy["CUSTOM_SERVER"]="运营商或自定义配置"
    policy["NO_SIM"]="数据卡未就绪"
    policy["OTHER_SIM"]="非国内卡，沿用原配置"
    policy["ROAMING"]="漫游或境外网络"
    print "增强型 GPS  " yesno(d["assistedRequested"]) "    千寻  " yesno(d["domesticEnabled"])
    print "SUPL  " (p in policy ? policy[p] : "未知")
    print ""
    if (d["mock"]=="true") {
        print "模拟定位中，已隐藏卫星和缓存数据"
    } else if (d["mock"]!="false") {
        print "暂未读取到卫星状态"
    } else {
        if (d["started"]=="true") {
            print "卫星定位  " (d["fixes"]+0>0 ? "本次已有定位" : "正在等待首次定位")
            if (d["total"] ~ /^[0-9]+$/) {
                print "有信号  " countof(d["positive"]) " / " d["total"] "    参与解算  " countof(d["used"])
                print "北斗记录  " countof(d["beidou"]) "    参与解算  " countof(d["beidouUsed"])
                print "载噪比高于 20 dB-Hz  " countof(d["strong"]) " 路"
            } else print "暂无近期卫星信号样本"
            if (d["lastFixAgeMs"] ~ /^[0-9]+$/) print "距上次定位  " d["lastFixAgeMs"] " ms"
        } else if (d["started"]=="false") {
            print "卫星定位  空闲"
            print "开始导航后再点操作，可查看信号"
        } else print "暂未读取到卫星状态"
        if (d["ttffMs"] ~ /^[0-9]+$/) {
            print (d["started"]=="true" ? "首次定位  " : "上次导航首次定位  ") d["ttffMs"] " ms"
            print "定位次数  " countof(d["fixes"]) "    间断  " countof(d["gaps"])
        }
        print ""
        cache()
        print ""
        print "高通 XTRA  " (xtra=="running" ? "运行中" : (xtra=="" ? "状态未知" : "未运行"))
        if (d["history"]=="ok") {
            print "主数据下载  " download("main")
            print "完整性下载  " download("integrity")
        } else if (d["history"]=="uncertain") print "下载记录暂无法确认，请稍后重试"
        else print "下载记录暂时无法读取"
    }
    print ""
    if ("requests" in d) {
        print "系统辅助网络（累计，不含 XTRA）"
        print "请求  " countof(d["requests"]) "    接通  " countof(d["opened"]) "    失败  " countof(d["failed"])
    }
    if (d["supported"]=="true") print "PSDS 注入  " countof(d["injections"]) "    失败  " countof(d["downloadFailures"])
    if (p=="DOMESTIC") print "千寻是否返回数据仍无法确认"
}')
# ReSukiSU queues stdout on its main thread. Let the final lines drain before exit.
printf '%s\n' "${report:-未能生成诊断摘要，请检查 KernelSU 工具。}"
/system/bin/sleep 1
