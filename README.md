# Infinity X · athens

Redmi K100 Pro（`athens`）的 Android 17 构建清单。将 [default.xml](default.xml) 放入 Infinity X `17` 分支的 `.repo/local_manifests/`。HFCL 跟踪 `master`。

[补丁工具](tools/apply-patches.py) 按 [series.json](patches/series.json) 的顺序应用补丁。[构建脚本](tools/build.sh) 默认生成 GApps 版，设置 `WITH_GAPPS=false` 可构建 Vanilla 版。

[R6 更新日志](docs/CHANGELOG-r6.txt) · [来源与许可](NOTICE.md)
