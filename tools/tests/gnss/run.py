#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Local-only R5 GNSS action checks using AOSP host libraries and BusyBox."""

import argparse
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
TOOL = HERE.parents[1] / "gnss"


def build(root, compiler, tmp):
    binder = root / "frameworks/native/libs/binder/ndk"
    generated = root / "out/soong/.intermediates/hardware/interfaces/gnss/aidl/android.hardware.gnss-V4-ndk-source/gen"
    lib = root / "out/host/linux-x86/lib64"
    subprocess.run([
        compiler, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-D__INTRODUCED_IN(x)=",
        "-ffunction-sections", "-fdata-sections", "-fno-exceptions", "-fno-rtti",
        "-isystem", binder / "include_ndk", "-isystem", binder / "include_platform",
        "-isystem", binder / "include_cpp", "-I", generated / "include",
        "-I", root / "external/sqlite/dist/sqlite-default",
        HERE / "status_test.cpp", generated / "android/hardware/gnss/IGnssDebug.cpp",
        "-Wl,--gc-sections", f"-Wl,-rpath,{lib}", f"-L{lib}", "-lbinder_ndk", "-lsqlite",
        "-o", tmp / "status_test",
    ], check=True)
    subprocess.run([tmp / "status_test"], cwd=tmp, check=True)


def history(tmp):
    def read():
        return subprocess.check_output([tmp / "status_test", "history"], cwd=tmp, text=True)

    db = tmp / "xtra.sqlite"
    assert read().strip() == "XTRA history=uncertain" and not db.exists()
    now = int(time.time())
    connection = sqlite3.connect(db)
    with connection:
        connection.execute("CREATE TABLE items(name TEXT PRIMARY KEY, value BLOB)")
        connection.executemany("INSERT INTO items VALUES (?,?)", [
            ("xtradownloadtime", str(now - 7200).encode()),
            ("xtraintdownloadtime", str(now - 600).encode()),
            ("extra", b"NEVER_PRINT"),
        ])
    before = db.read_bytes(), db.stat().st_mtime_ns
    result = read()
    assert "mainAge=120 " in result and "integrityAge=10\n" in result and "NEVER_PRINT" not in result
    assert before == (db.read_bytes(), db.stat().st_mtime_ns)
    with connection:
        connection.execute("UPDATE items SET value=?", (b"-1",))
        connection.execute("UPDATE items SET value=? WHERE name='xtradownloadtime'",
                           (str(now + 3600).encode(),))
    connection.close()
    assert read().strip() == "XTRA history=ok"
    (tmp / "xtra.sqlite-wal").touch()
    assert read().strip() == "XTRA history=uncertain"
    print("SQLite history checks passed")


def action(tmp, busybox):
    (tmp / "busybox").symlink_to(busybox)
    script = (TOOL / "action.sh").read_text().replace("/data/adb/modules/athens_r5_gnss", ".")
    script = script.replace("/data/adb/ksu/bin/busybox", "./busybox").replace("/system/bin/", "./")
    (tmp / "action.sh").write_text(script)
    for name, command in {
        "dumpsys": 'test "$*" = "-t 5 location --athens-gnss" && cat stats',
        "getprop": 'echo running',
        "sleep": ':',
        "gnss-status": 'echo called >> calls; cat cache; exit "$(cat code)"',
    }.items():
        exe = tmp / name
        exe.write_text("#!/bin/sh\n" + command + "\n")
        exe.chmod(0o700)
    active = """Athens GPS mock=false
Athens SUPL policy=DOMESTIC assistedRequested=true domesticEnabled=true positionMode=1
Athens AGPS network state=CLOSED requests=0 opened=0 failed=0
Athens PSDS supported=false injections=0 downloadFailures=0
Athens GNSS Snapshot[started=true, ttffMs=29502, lastFixAgeMs=729, fixes=29, gaps=0, total=72, used=27, positive=35, strong=28, beidou=28, beidouUsed=5]
NEVER_PRINT
"""
    cache = """XTRA history=ok main=12-14T01:04 mainAge=2436 integrity=12-15T15:34 integrityAge=125
HAL chip=ok broadcast=32 normal=8 extended=6 other=0 predicted=12 youngest=120 oldest=2460
"""
    def render(stats=active, extra=cache, state="ready", called=True, code=0):
        for key, value in {"state": state + "\n", "stats": stats, "cache": extra,
                           "calls": "", "code": str(code)}.items():
            (tmp / key).write_text(value)
        output = subprocess.check_output(["./busybox", "sh", "action.sh"], cwd=tmp, text=True)
        assert "NEVER_PRINT" not in output and bool((tmp / "calls").read_text()) == called
        return output

    display = render()
    for token in ("35 / 72", "29502 ms", "46 颗", "短期 8", "长期 6", "2小时 至 41小时",
                  "40小时36分前", "2小时5分前", "不含 XTRA", "请求  0"):
        assert token in display, (token, display)
    waiting = render(active.replace("29502", "-1").replace("fixes=29", "fixes=0").replace("total=72", "total=-1"))
    assert "正在等待首次定位" in waiting and "暂无近期" in waiting and "-1" not in waiting.split("高通 XTRA")[0]
    idle = render(active.replace("started=true", "started=false"))
    assert "上次导航首次定位" in idle and "有信号" not in idle
    mock = render(active.replace("mock=false", "mock=true"), called=False)
    assert "模拟定位" in mock and "29502" not in mock and "芯片星历" not in mock
    assert "启动中" in render(state="pending", called=False)
    assert "未读到" in render("NEVER_PRINT", called=False)
    partial = render(extra="XTRA history=uncertain\nHAL chip=invalid\n")
    assert "29502 ms" in partial and "暂无法确认" in partial and "格式不兼容" in partial
    assert "暂时无法读取" in render(extra="")
    timeout = render(extra=cache.split("HAL ")[0], code=124)
    assert "查询超时" in timeout and "40小时36分前" in timeout and "29502 ms" in timeout
    print("BusyBox action checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("android_root", type=Path)
    parser.add_argument("--clangxx", default="clang++")
    parser.add_argument("--busybox", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="gnss-action-") as directory:
        tmp = Path(directory)
        build(args.android_root.resolve(), args.clangxx, tmp)
        history(tmp)
        action(tmp, args.busybox.resolve())
