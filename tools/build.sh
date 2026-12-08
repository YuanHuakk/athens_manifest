#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
: "${TREE:?Set TREE to the Evolution X source root}"
record_sources=false
if [[ "${1:-}" == --record-sources ]]; then
    record_sources=true
    script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
    shift
fi
export WITH_GMS="${WITH_GMS:-true}"
case "$WITH_GMS" in
    true)
        if [[ "${ATHENS_STOCK_NFC_BUILD:-}" == true ]]; then
            export OUT_DIR="${OUT_DIR:-out-athens-stock-nfc}"
        fi
        ;;
    false)
        if [[ "${ATHENS_STOCK_NFC_BUILD:-}" == true ]]; then
            export OUT_DIR="${OUT_DIR:-out-athens-stock-nfc-vanilla}"
        else
            export OUT_DIR="${OUT_DIR:-out-vanilla}"
        fi
        ;;
    *)
        echo "WITH_GMS must be true or false (got $WITH_GMS)" >&2
        exit 2
        ;;
esac
cd "$TREE"
source "build/envsetup.sh"
requested_variant="${BUILD_VARIANT:-user}"
lunch "lineage_athens-$requested_variant"
if [[ "${TARGET_PRODUCT:-}" != lineage_athens || "${TARGET_BUILD_VARIANT:-}" != "$requested_variant" ]]; then
    echo "Could not select lineage_athens-$requested_variant (selected ${TARGET_PRODUCT:-unset}-${TARGET_BUILD_VARIANT:-unset})" >&2
    exit 1
fi
if [ "$#" -eq 0 ]; then set -- evolution; fi
if [[ "$record_sources" == true ]]; then
    snapshot_dir="$(mktemp -d)"
    trap 'rm -rf -- "$snapshot_dir"' EXIT
    snapshot_args=("$PWD" "$ANDROID_PRODUCT_OUT" "$snapshot_dir/state.json")
    python3 "$script_dir/release_sources.py" prepare "${snapshot_args[@]}"
fi
m -j"${JOBS:-12}" "$@"
if [[ "$record_sources" == true ]]; then
    python3 "$script_dir/release_sources.py" finish "${snapshot_args[@]}"
fi
