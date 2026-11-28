# Athens 内核

Infinity X 使用国行 `OS4.0.6.0.XPICNXM` 线刷包的内核和模块。原厂 Android 17 使用 Android 16 GKI `6.12.69-android16-6-g0a1dc0413ec7-ab16271006-4k`。`boot` 和 `vendor` 安全补丁日期为 `2026-10-01`，启动链回滚索引下限为 `1790812800`。

## 构建输入

准备脚本核对内核版本，按原厂顺序拆出 12 个 DTB，并将模块和加载清单写入新的 `device/xiaomi/athens-kernel/`。[内核准备命令](BUILD.md#准备内核输入)

`kernel-headers.tar.gz` 将 GKI 通用、ARM64 和 QTI 的 UAPI 依次合并到 `usr/include/`，后加入的文件覆盖同名文件。[固定的 GKI 和 QTI 源码版本](../uapi-sources.json)

HAL 使用 Bionic 通用头文件和单独清洗的 `athens_qti_kernel_headers`。迁移内核输入时一并复制 `Android.bp` 和 `qti-include/`。已有完整内核输入时，可在准备命令中加 `--qti-headers-only` 更新这两项。

| 406 构建输入 | SHA-256 |
| --- | --- |
| `kernel`（与 AOSP 构建 `16271006` 的 ARM64 4 KiB `Image` 一致） | `2bdda2f4c4365b40f1ca7422d0bb9b8adb587c46f5a4f87bcbff00b82c300e9d` |
| `vendor_ramdisk/msm_drm.ko` 和 `vendor_dlkm/msm_drm.ko` | `d375791cdcf563962b627e3a6c5849c3423f9ccc66aea8b44d42dccfa7f7f197` |

## 显示驱动

ROM 使用原厂 `msm_drm.ko`，Build ID 为 `f852df29151bc376aca0ff9ff6f707d7ba1c3d56`，可从 `/sys/module/msm_drm/notes/.note.gnu.build-id` 核对。

原厂驱动共用动矢缓冲区，后一帧可能覆盖前一帧。MiVK 在原神 120 Hz 且完成画面配对时，为上一帧的显示信号预留最多 2 ms。修复后的 81 秒实战采样未观察到覆盖。[插帧和 Scene 读数](DISPLAY.md)

按 DRM 提交绑定动矢的内核补丁用于主机回归。脚本从 MiCode 显示驱动仓库的 `1f1cd9c1b674014ae6ca324ffea12c96e121d6e1` 取出相关文件，在临时目录应用补丁并运行测试。[内核补丁](../patches/kernel/0001-msm-bind-nova-emv-to-display-commit.patch)

```bash
# DISPLAY_SRC 指向含上述提交的 MiCode 显示驱动 Git 检出
python3 "$MANIFEST_REPO/patches/kernel/verify-emv-commit.py" "$DISPLAY_SRC"
```

自编模块需要匹配 406 的 Athens Kleaf 配置及 Novatek D2 源码或可重链接对象和头文件。替换驱动前先核对模块依赖和符号 CRC，再一起更新 `vendor_ramdisk` 和 `vendor_dlkm` 中的 `msm_drm.ko` 并重建对应镜像。
