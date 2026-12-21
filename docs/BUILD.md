# Evolution X 首次构建

默认构建 GApps。Vanilla 使用 `WITH_GMS=false`，可跳过 Pixel Tips。已有工作区见[本地开发](DEVELOPMENT.md)。

## 准备

- Linux 主机需安装 AOSP 构建依赖、Git、Git LFS、repo、Python 3.11+、`erofs-utils`、`lz4`、`cpio` 和 Android SDK Build Tools 37.0.0。JDK 21 随源码提供。
- 解压国行 [OS4.0.6.0.XPICNXM 线刷包](https://bigota.d.miui.com/OS4.0.6.0.XPICNXM/athens_images_OS4.0.6.0.XPICNXM_20261026.0000.00_17.0_cn_8452ad1aa7.tgz)（MD5 `8452ad1aa7a38e6f2fd0463704791660`）。`IMAGES` 下应有 `super.img`、`boot.img`、`vendor_boot.img` 和 `dtbo.img`。
- 替换下方绝对路径。`TREE` 使用独立空目录，`STOCK` 和 `device/xiaomi/athens-kernel` 由脚本新建。

```bash
export MANIFEST_REPO="/path/to/athens_manifest"
export TREE="/path/to/evox-athens"
export IMAGES="/path/to/athens_images_OS4.0.6.0.XPICNXM_17.0/images"
export STOCK="/path/to/extracted-stock"
export UAPI_CACHE="/path/to/uapi-sources-os4"
export ANDROID_SDK_ROOT="/path/to/android-sdk"
```

## 同步源码

已有 `evox-17` 工作副本可跳过 `git clone`。

```bash
git clone --branch evox-17 "https://github.com/YuanHuakk/athens_manifest.git" "$MANIFEST_REPO"
mkdir -p "$TREE"
cd "$TREE"
repo init -u "https://github.com/Evolution-X/manifest" -b cnb --git-lfs
install -D -m 644 "$MANIFEST_REPO/default.xml" ".repo/local_manifests/athens.xml"
repo sync -c -j12 --no-clone-bundle
python3 "$MANIFEST_REPO/tools/apply-patches.py" --tree "$TREE"
```

脚本先检查[全部补丁](../patches/series.json)，加 `--check` 可只检查。若设备树补丁 `0003` 在 `mipush/athens-mipush.xml` 冲突，先核对设备树版本。该补丁还包含 NFC 适配，跳过会漏掉相关配置。

## 原厂文件与内核

在源码根目录执行。提取脚本同时生成 Athens 和 SM8850 公共树的 vendor 文件。首次准备[内核输入](KERNEL.md)需联网下载 UAPI 源码。

```bash
python3 "$MANIFEST_REPO/tools/prepare-stock.py" --tree "$TREE" --images "$IMAGES" --output "$STOCK"
(cd "$TREE/device/xiaomi/athens" && ./extract-files.py "$STOCK")
python3 "$MANIFEST_REPO/tools/prepare-kernel.py" --tree "$TREE" \
  --images "$IMAGES" --stock "$STOCK" --uapi-cache "$UAPI_CACHE" \
  --output "$TREE/device/xiaomi/athens-kernel"
```

## 相机与耳机

相机版本为 `6.7.000480.0`，原包 SHA-256 为 `fc3922743a7a526d7eab5e818d769144ce789088dd2016607866cb731dea0b8e`。示例使用开发测试密钥。发布时相机与 ROM 必须使用同一套平台签名。

```bash
device="$TREE/device/xiaomi/athens"
security="$TREE/build/make/target/product/security"
python3 "$MANIFEST_REPO/tools/prepare-miui-camera.py" --tree "$TREE" \
  --stock-apk "$STOCK/product/priv-app/MiuiCamera/MiuiCamera.apk" \
  --build-tools "$ANDROID_SDK_ROOT/build-tools/37.0.0" \
  --key "$security/platform.pk8" --cert "$security/platform.x509.pem" \
  --output "$device/camera/MiuiCamera.apk"
```

启用耳机服务（`ATHENS_EARBUDS_BUILD=true`）时，先准备协议文件。

```bash
python3 "$MANIFEST_REPO/tools/prepare-earbuds.py" --tree "$TREE" \
  --stock "$STOCK" --output "$device/earbuds/inputs"
```

## Pixel Tips（仅 GApps）

下载 [Pixel Tips 6.0.0.734377952](https://github.com/gm-stuffs/google_mustang_dump/blob/12c4fb58093a30da53829e7aeb36589e3754ef9c/product/priv-app/TipsPrebuilt_v6.0.0.734377952/TipsPrebuilt_v6.0.0.734377952.apk)。脚本校验原签名 APK 的哈希后复制到本地。

```bash
python3 "$MANIFEST_REPO/tools/prepare-pixel-tips.py" \
  --apk "/path/to/TipsPrebuilt.apk" --output "$device/tips/TipsPrebuilt.apk"
```

## 原厂 NFC（可选）

默认使用系统 NFC。如需原厂 NFC，先准备 406 组件，再给构建命令加前缀 `ATHENS_STOCK_NFC_BUILD=true`。两种 NFC 配置间的保数据 OTA 切换尚未验证。

```bash
python3 "$device/nfc/prepare_stock_nfc.py" --stock "$STOCK" --output "$device/nfc/stock/inputs"
```

## 编译与导出

[构建脚本](../tools/build.sh) 默认选择 `lineage_athens-user`，并行度为 `JOBS=12`。只检查配置可用目标 `nothing`，调试版加 `BUILD_VARIANT=userdebug`。

```bash
bash "$MANIFEST_REPO/tools/build.sh"                   # GApps
# WITH_GMS=false bash "$MANIFEST_REPO/tools/build.sh"  # 改用 Vanilla 时执行此行
```

显式指定的 `OUT_DIR` 优先于下表。

| 版本 | 系统 NFC | 原厂 NFC |
| --- | --- | --- |
| GApps | `out/` | `out-athens-stock-nfc/` |
| Vanilla | `out-vanilla/` | `out-athens-stock-nfc-vanilla/` |

在 `build.sh` 后、目标名前加 `--record-sources` 可生成 `.sources.tar.gz`，导出时自动校验并复制。替换示例中的 OTA 路径和导出目录，版本号用 `r` 加不带前导零的正整数。

```bash
python3 "$MANIFEST_REPO/tools/export-candidate.py" "/path/to/EvolutionX-17.0-YYYYMMDD-athens-VERSION-Unofficial.zip" \
  "/path/to/releases" --revision r1
```

## 更新现有源码

在更新 `athens_manifest` 前，用上次应用的补丁回退源码。

```bash
python3 "$MANIFEST_REPO/tools/apply-patches.py" --tree "$TREE" --reverse
```

回退成功后，可更新 `athens_manifest` 工作副本，再同步上游并重新应用补丁。

```bash
cd "$TREE" &&
  install -D -m 644 "$MANIFEST_REPO/default.xml" ".repo/local_manifests/athens.xml" &&
  repo sync -c -j12 --no-clone-bundle &&
  python3 "$MANIFEST_REPO/tools/apply-patches.py" --tree "$TREE"
```
