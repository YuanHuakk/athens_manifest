#!/usr/bin/env bash
set -euo pipefail
manifest_root=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
source_tree=${1:-/home/huakk/infinity-athens}
java_bin="$source_tree/prebuilts/jdk/jdk21/linux-x86/bin"
island_src="$source_tree/frameworks/base/packages/SystemUI/src/com/android/systemui"
check_dir=$(mktemp -d)
trap 'rm -rf "$check_dir"' EXIT
json_src="$source_tree/libcore/json/src/main/java"
json_deps="$source_tree/libcore/luni/src/main/java:$source_tree/frameworks/libs/modules-utils/java:$source_tree/tools/platform-compat/java"
"$java_bin/javac" -d "$check_dir" -sourcepath "$json_src:$json_deps" "$json_src"/org/json/*.java
JAVA_HOME="${java_bin%/bin}" "$source_tree/external/kotlinc/bin/kotlinc" \
    -classpath "$check_dir" \
    "$island_src/axdynamicbar/model/LiveActivity.kt" \
    "$island_src/axdynamicbar/data/source/DomesticActivityParser.kt" \
    "$island_src/axdynamicbar/data/source/HyperOsFocusSources.kt" \
    "$source_tree/vendor/xiaomi/hyperos_compat/systemui/src/com/android/systemui/axdynamicbar/data/source/HyperOsFocusNotificationParser.kt" \
    "$manifest_root/tools/tests/island_activity/ActivityParserTest.kt" \
    -include-runtime -d "$check_dir/activity.jar"
"$java_bin/java" -cp "$check_dir/activity.jar:$check_dir" ActivityParserTestKt
"$java_bin/javac" -d "$check_dir" \
    "$island_src/statusbar/phone/DynamicIslandLayout.java" \
    "$manifest_root/tools/tests/island_activity/DynamicIslandLayoutTest.java"
"$java_bin/java" -cp "$check_dir" DynamicIslandLayoutTest
