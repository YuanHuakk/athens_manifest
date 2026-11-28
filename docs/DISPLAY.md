# 显示增强与插帧

Infinity X 的 Athens 显示增强使用 HyperOS 406 配置，显示桥为 Novatek NT72336。

## 开关

| 入口 | 选项 | Settings.Secure |
| --- | --- | --- |
| GameSpace → 游戏中选项 | 本地游戏独显增强 | `gamespace_athens_game_enhancement` |
| GameSpace → 游戏中选项 | 游戏 HDR | `gamespace_athens_game_hdr` |
| GameSpace → 游戏中选项 | 云游戏超分辨率 | `gamespace_athens_cloud_game_sr` |
| 设置 → 显示 | 视频插帧和超分辨率 | `gamespace_athens_video_enhancement` |

四项默认关闭。本地游戏的四档为关闭（0）、插帧（1）、超分辨率（2）、插帧和超分辨率（4）。游戏 HDR 适用于支持的游戏，屏幕需运行在 60 或 120 Hz。云游戏超分用于受支持的全屏应用，视频增强用于受支持的横屏全屏播放器。

GameSpace 随系统启动，游戏列表存于 `Settings.System.gamespace_game_list`。本地增强按 406 档案匹配前台游戏、帧率和板温。原神单开插帧可走 MiVK，插帧和超分同时开启时走普通 MEMC 和超分。单开超分会临时切到物理 60 Hz。

## 温控

`vendor.infinityx.athens.thermal-service` 按游戏的原厂分组切换 `sconfig`。本地增强匹配档案后申请性能场景，退出时归还。原神实测均衡 → 性能 → 均衡为 19 → 25 → 19。

| 原神 406 档案 | 停止插帧 | 恢复插帧 |
| --- | --- | --- |
| 性能（25） | 46.7 °C | 45 °C |
| 均衡（19） | 43 °C | 41 °C |

60→120 档保持范围为 54–66 fps，容许的短时偏离最多持续 5 秒。

## 帧率读数

Novatek `InvokeID:48` 返回值的高 32 位是插帧倍率，1 表示关闭，2 表示两倍。`InvokeID:53` 返回服务上报的输出帧率。GameSpace 用应用渲染帧率乘以倍率。Scene 的 `measured_fps` 读 SDE CRTC 的提交节奏，录制时也可从 SurfaceFlinger 获取当前插帧会话的估算帧率。面板每秒显示多少张不同的画面，尚未直接测量。

FrameMaster 确认增强生效后，`sys.athens.memc_pacing` 启动 SurfaceFlinger 的连续合成。每次提交安排下一次 vsync 合成。

原神在性能场景（`sconfig=25`）复测，`measured_fps` 为 119.8，NVT 倍率为 2。

## 上机核对

```bash
adb shell cat /sys/class/drm/card0-sde-crtc-0/measured_fps
adb shell cat /sys/class/thermal/thermal_message/sconfig
adb shell cat /sys/class/thermal/thermal_message/board_sensor_temp
```

`board_sensor_temp` 的单位是毫摄氏度。
