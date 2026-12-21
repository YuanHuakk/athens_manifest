# 内核输入

Athens 使用国行 `OS4.0.6.0.XPICNXM` 的预编译内核 `6.12.69-android16-6-g0a1dc0413ec7-ab16271006-4k`。系统为 Android 17，GKI 基于 Android 16。[准备脚本](../tools/prepare-kernel.py) 只提取内核和生成头文件。

| `device/xiaomi/athens-kernel/` 下的文件 | 来源 |
| --- | --- |
| `kernel`、`dtbo.img` | `boot.img` 中的内核和原厂 DTBO |
| `dtb/raw01.dtb` 至 `raw12.dtb`、`vendor_ramdisk/` | `vendor_boot.img` 中按原顺序拆分的 DTB 和启动模块 |
| `vendor_dlkm/`、`system_dlkm/`、`system_dlkm_flatten/` | 对应分区的内核模块，保留加载清单和相对符号链接 |
| `kernel-headers.tar.gz` | [UAPI 源码](../uapi-sources.json)中的 GKI、ARM64 和 QTI 头，同名文件以 QTI 为准 |
| `Android.bp`、`qti-include/` | 经 Bionic 清洗的 QTI 扩展头及其 Soong 库，迁移时须一起复制 |

更换固件前核对设备树 `BoardConfig.mk` 中的补丁日期、回滚下限，以及 `pvmfw` 和 `countrycode` 的原厂 AVB 描述符。

## 补齐 QTI 头文件

首次构建按[原厂文件与内核](BUILD.md#原厂文件与内核)操作。已有内核目录缺少 `athens_qti_kernel_headers` 时，复用匹配的 UAPI 缓存执行下列命令。通用接口使用 Bionic 头，IPA 头由 `hardware/qcom-caf/sm8850/dataipa` 提供。

```bash
python3 "$MANIFEST_REPO/tools/prepare-kernel.py" --qti-headers-only \
  --tree "$TREE" --uapi-cache "$UAPI_CACHE" --output "$TREE/device/xiaomi/athens-kernel"
```

## EMV 驱动回归（可选）

ROM 沿用原厂 `msm_drm.ko`。[显示驱动补丁](../patches/kernel/)用于主机回归。将 `DISPLAY_SRC` 指向含提交 `1f1cd9c1b674014ae6ca324ffea12c96e121d6e1` 的 MiCode 驱动仓库。

```bash
python3 "$MANIFEST_REPO/patches/kernel/verify-emv-commit.py" "$DISPLAY_SRC"
```

另编模块需匹配 406 的 Kleaf 配置、Novatek D2 头文件及源码或可重链接对象。该提交的 `msm/driver_novatek` 指向仓库外部。
