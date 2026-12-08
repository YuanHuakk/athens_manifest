# 本地开发

跨 ROM 的改动放在共享设备树，Infinity X 补丁和构建工具放在本仓库。[首次构建准备](BUILD.md)

## 绑定工作区

按 `default.xml` 中 `device/xiaomi/athens` 的 revision 单独检出设备树，从清单仓库根目录运行。每个清单副本绑定一套工作区，状态存在 `.local/`。

```bash
python3 tools/workspace.py configure \
  --tree /path/to/infinity-athens \
  --device /path/to/android_device_xiaomi_athens \
  --stock /path/to/extracted-stock \
  --sdk /path/to/android-sdk
```

## 同步与构建

| 命令 | 用途 |
| --- | --- |
| `python3 tools/workspace.py status` | 检查要同步的改动 |
| `python3 tools/workspace.py sync` | 同步设备树和补丁 |
| `python3 tools/workspace.py build nothing` | 同步并检查构建配置 |
| `python3 tools/workspace.py build` | 同步并构建 ROM |
| `python3 tools/workspace.py build --record-sources` | 构建发布包并保存源码快照 |
| `python3 tools/workspace.py build cameraserver` | 同步并构建指定目标 |

`sync` 会同步设备树的文件删除，遇到未记录的源码改动会停在冲突文件。vendor、内核、APK 和 `out` 可继续使用。更新源码后也要对齐独立检出的设备树。[更新源码](BUILD.md#更新现有源码)

`build` 调用 `tools/build.sh`。[默认配置和开关](BUILD.md#编译与导出)

专有文件清单改动后运行 `python3 tools/workspace.py vendor`。相机处理脚本改动后运行 `python3 tools/workspace.py camera`，发布包的签名用 `KEY` 和 `CERT` 指定。耳机 SDK 和 JNI 输入通过 `python3 tools/workspace.py earbuds` 从已配置的 406 固件提取。这些命令都会先同步。

## 导出框架补丁

在清单仓库导出补丁。新增文件用 `--include` 指定项目内的相对路径。

```bash
python3 tools/workspace.py capture frameworks/av
python3 tools/workspace.py capture hardware/xiaomi --include path/to/new/source.cpp
```

`capture` 将现有补丁之外的改动导出为新补丁，并登记到 `patches/series.json`。它纳入已跟踪文件及 `--include` 指定的新文件。新项目先在清单中登记 `project` 和 `patches`。直接改补丁后运行 `sync`。

## 提交前检查

```bash
ruff check .
ruff format --check .
python3 -m unittest discover -s tests -v
```
