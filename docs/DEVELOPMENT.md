# 本地开发

先按[构建指南](BUILD.md)准备源码和原厂文件，再单独检出 `android_device_xiaomi_athens` 的 `android-17` 分支。在 `athens_manifest` 根目录绑定工作区，路径和同步状态保存在 `.local/`。

```bash
python3 "tools/workspace.py" configure \
  --tree "/path/to/pixelos" --device "/path/to/android_device_xiaomi_athens" \
  --stock "/path/to/extracted-stock" --sdk "/path/to/android-sdk"
```

## 同步与编译

`sync` 将独立设备树里的已跟踪文件和未忽略的新文件同步到构建目录，**删除也会同步**。构建副本有未归档改动时会停止。[更新上游](BUILD.md#更新现有源码)后，先将独立设备树更新到相同版本。

```bash
python3 "tools/workspace.py" status              # 只检查差异
python3 "tools/workspace.py" sync                # 同步设备树和补丁
python3 "tools/workspace.py" build nothing       # 检查配置
python3 "tools/workspace.py" build cameraserver  # 编译指定模块
python3 "tools/workspace.py" build pixelos     # 增量构建整包
```

`build` 先同步源码，再复用已有构建输入。修改原厂文件或处理脚本后，按需重新生成输入。

```bash
python3 "tools/workspace.py" vendor   # 提取专有文件
python3 "tools/workspace.py" camera   # 发布签名用 KEY 和 CERT 指定
python3 "tools/workspace.py" earbuds  # 准备耳机协议文件
```

排查蓝牙可用 `ATHENS_APTX_ADAPTIVE_TEST_BUILD=false` 关闭 aptX Adaptive。WLAN 驱动读数默认关闭，按需设置 `ATHENS_WLAN_READBACK_TEST_BUILD=true`。PixelOS 未集成 GameSpace 侧栏。

## 导出调试改动

`capture` 将源码树中已登记项目的改动保存为补丁。新增项目先加入 [series.json](../patches/series.json)，新文件用 `--include` 指定项目内相对路径。直接编辑补丁后运行 `sync`。

```bash
python3 "tools/workspace.py" capture "frameworks/av"
python3 "tools/workspace.py" capture "hardware/xiaomi" --include "path/to/new/source.cpp"
```

## 检查工具

```bash
ruff check "."
ruff format --check "."
python3 -m unittest discover -s "tests" -v
```
