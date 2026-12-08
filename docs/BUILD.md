# 构建 Infinity X

## 依赖和原厂文件

- x86-64 Linux，`repo`、Git、Git LFS、Python 3.11+。AOSP 依赖包括 make、GCC/G++、flex、bison、bc、zip/unzip、rsync、libssl-dev、libxml2-utils 和 zlib 开发包。
- 提取需要 `erofs-utils`、`lz4`、`cpio` 和 Python 包 `cryptography`。相机签名用 SDK Build Tools 37.0.0。JDK 21 和 25 随源码同步。
- 国行 `OS4.0.6.0.XPICNXM` 线刷包。[小米下载](https://cdnorg.d.miui.com/OS4.0.6.0.XPICNXM/athens_images_OS4.0.6.0.XPICNXM_20261026.0000.00_17.0_cn_8452ad1aa7.tgz)
- GAPPS 版使用 Pixel Tips `6.0.0.734377952` 原签 APK，为 Turbo 提供高温提醒。[固定版本下载](https://raw.githubusercontent.com/gm-stuffs/google_mustang_dump/12c4fb58093a30da53829e7aeb36589e3754ef9c/product/priv-app/TipsPrebuilt_v6.0.0.734377952/TipsPrebuilt_v6.0.0.734377952.apk)

## 同步源码

命令在同一个 Bash 会话执行，路径用绝对路径。已有清单时跳过克隆，将 `MANIFEST_REPO` 指向现有副本。

```bash
git clone --branch infinity-x-17 --single-branch https://github.com/YuanHuakk/athens_manifest.git
export MANIFEST_REPO="$PWD/athens_manifest"
export TREE="$PWD/infinity-athens" IMAGES="$PWD/images-406" STOCK="$PWD/stock-406"
export UAPI_CACHE="$PWD/uapi-cache" RELEASE_DIR="$PWD/releases"
export FASTBOOT_TGZ=/path/to/athens-406.tgz
export PIXEL_TIPS_APK=/path/to/TipsPrebuilt.apk
export ANDROID_SDK_ROOT=/path/to/android-sdk

mkdir -p "$TREE" && cd "$TREE"
repo init --no-repo-verify --git-lfs -u https://github.com/ProjectInfinity-X/manifest \
  -b 17 -g default,-mips,-darwin,-notdefault
install -Dm644 "$MANIFEST_REPO/default.xml" .repo/local_manifests/athens.xml
repo sync -c -j12 --no-clone-bundle
python3 "$MANIFEST_REPO/tools/apply-patches.py" --tree "$TREE"
```

只检查补丁时给 `apply-patches.py` 加 `--check`。

## 提取原厂文件

```bash
printf '%s  %s\n' 8452ad1aa7a38e6f2fd0463704791660 "$FASTBOOT_TGZ" | md5sum -c - &&
  mkdir -p "$IMAGES" &&
  tar -xf "$FASTBOOT_TGZ" -C "$IMAGES" --strip-components=2 \
    athens_images_OS4.0.6.0.XPICNXM_17.0/images/{super,boot,vendor_boot,dtbo}.img &&
  python3 "$MANIFEST_REPO/tools/prepare-stock.py" --tree "$TREE" --images "$IMAGES" --output "$STOCK"
```

已有镜像时，将 `IMAGES` 指向原厂 `images/`，直接运行 `prepare-stock.py`。`STOCK` 必须是新目录，脚本提取 A 槽。

## 准备内核输入

```bash
python3 "$MANIFEST_REPO/tools/prepare-kernel.py" --tree "$TREE" --images "$IMAGES" \
  --stock "$STOCK" --uapi-cache "$UAPI_CACHE" --output "$TREE/device/xiaomi/athens-kernel"
```

`athens-kernel` 必须是新目录。`UAPI_CACHE` 可复用。内核和头文件版本见[内核输入](KERNEL.md)。

## 准备 vendor 和小米相机

先应用清单补丁。Infinity X 的 SM8850 补丁从维护分支选回 Athens 406 使用的 HAL 和提取规则，vendor 文件按这套规则生成。

```bash
(cd "$TREE/device/xiaomi/athens" && ./extract-files.py "$STOCK")

camera="$STOCK/product/priv-app/MiuiCamera/MiuiCamera.apk"
platform="$TREE/build/make/target/product/security/platform"
printf '%s  %s\n' fc3922743a7a526d7eab5e818d769144ce789088dd2016607866cb731dea0b8e "$camera" | sha256sum -c - &&
  python3 "$MANIFEST_REPO/tools/prepare-miui-camera.py" --tree "$TREE" --stock-apk "$camera" \
    --build-tools "$ANDROID_SDK_ROOT/build-tools/37.0.0" \
    --key "${KEY:-${platform}.pk8}" --cert "${CERT:-${platform}.x509.pem}" \
    --output "$TREE/device/xiaomi/athens/camera/MiuiCamera.apk"
```

提取同时导入 406 计算器和 Joyose 游戏配置。相机版本为 `6.7.000480.0`。发布构建时，`KEY` 和 `CERT` 要与 ROM 的平台签名一致。

GAPPS 版需要准备 Pixel Tips。构建 VANILLA 可跳过这一步。

```bash
python3 "$MANIFEST_REPO/tools/prepare-pixel-tips.py" --apk "$PIXEL_TIPS_APK" \
  --output "$TREE/device/xiaomi/athens/tips/TipsPrebuilt.apk"
```

Infinity X 默认启用耳机服务。首次启用时从 406 固件准备协议输入。

```bash
python3 "$MANIFEST_REPO/tools/prepare-earbuds.py" --tree "$TREE" --stock "$STOCK" \
  --output "$TREE/device/xiaomi/athens/earbuds/inputs"
```

## 准备小米 NFC 应用

`infinity_athens` 默认使用 406 原签 XMNfcNci、TSM 和 SecureElement。构建前准备原厂 APK 和门禁共享库。

```bash
nfc_dir="$TREE/device/xiaomi/athens/nfc"
install -m 0644 "$STOCK/system_ext/priv-app/RtMiCloudSDK/RtMiCloudSDK.apk" "$nfc_dir/RtMiCloudSDK.apk"
install -m 0644 "$STOCK/product/app/MIUIXiaomiAccount/MIUIXiaomiAccount.apk" "$nfc_dir/MIUIXiaomiAccount.apk"
install -m 0644 "$STOCK/product/app/XMSFKeeperCN/XMSFKeeperCN.apk" "$nfc_dir/XMSFKeeperCN.apk"
install -m 0644 "$STOCK/product/data-app/MIpay/MIpay.apk" "$nfc_dir/MIPay.apk"
python3 "$nfc_dir/prepare_stock_nfc.py" --stock "$STOCK" --output "$nfc_dir/stock/inputs"
```

## 编译与导出

默认 `infinity_athens-user`、GApps、SELinux Enforcing、`JOBS=12`。用 `BUILD_VARIANT=userdebug` 切调试版，`PRODUCT` 指定产品。

```bash
"$MANIFEST_REPO/tools/build.sh" nothing  # 检查构建图
WITH_GAPPS=true "$MANIFEST_REPO/tools/build.sh" --record-sources
WITH_GAPPS=false "$MANIFEST_REPO/tools/build.sh" --record-sources
```

GAPPS 和 VANILLA 都使用 `infinity_athens` 产品。默认输出分别位于
`$TREE/out/target/product/athens/` 和 `$TREE/out-vanilla/target/product/athens/`。
自定义 `OUT_DIR` 时给两种版本设不同目录。VANILLA 使用原生电话、短信和 Glimpse 相册，
保留小米计算器和 Athens 设备功能。直接用 `lunch` 时，先导出 `WITH_GAPPS` 和对应的 `OUT_DIR`。

下列开关默认开启，设为 `false` 可关闭。手动 `lunch` 前先导出变量。

| 环境变量 | 功能 |
| --- | --- |
| `ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD` | 单写者温控，含 vendor SELinux 和 FCM |
| `ATHENS_WLAN_READBACK_TEST_BUILD` | WLAN 状态读取 |
| `ATHENS_MIVK_TEST_BUILD` | MiVK 游戏动矢 |
| `ATHENS_APTX_ADAPTIVE_TEST_BUILD` | 406 aptX Adaptive |

发布时使用 `--record-sources`，将项目提交、补丁和构建参数存到 ZIP 旁的 `.sources.tar.gz`。用各版本目录中的 ZIP 导出发布包，配套 `init_boot.img` 也取自同一次构建。

导出时填本次 ZIP 的完整路径。将 `RELEASE_REVISION` 设为此次发布编号（小写 `r` 后接不带前导零的正整数）。脚本按包内 UTC 时间命名。ZIP 旁的快照会在校验后一起导出。

```bash
python3 "$MANIFEST_REPO/tools/export-candidate.py" \
  /path/to/Project_Infinity-X-4.2-athens-DD.MM.YYYY-GAPPS-UNOFFICIAL.zip \
  "$RELEASE_DIR" --revision "$RELEASE_REVISION"
```

复建还需另存额外的未提交源码改动、专有文件和签名输入。

## 更新现有源码

先保存本地改动，再用上次应用的清单撤回旧补丁。

```bash
python3 "$MANIFEST_REPO/tools/apply-patches.py" --tree "$TREE" --reverse &&
  git -C "$MANIFEST_REPO" pull --ff-only &&
  install -Dm644 "$MANIFEST_REPO/default.xml" "$TREE/.repo/local_manifests/athens.xml" &&
  (cd "$TREE" && repo sync -c -j12 --no-clone-bundle) &&
  python3 "$MANIFEST_REPO/tools/apply-patches.py" --tree "$TREE"
```
