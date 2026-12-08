#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
: "${TREE:?Set TREE to the PixelOS source root}"
# PixelOS seventeen inherits its Google packages unconditionally.
if [[ "${WITH_GAPPS:-true}" != true ]]; then
    echo "PixelOS 17 only supports GApps. WITH_GAPPS must be true (got '$WITH_GAPPS')." >&2
    exit 2
fi
if [[ "${WITH_GMS:-true}" != true ]]; then
    echo "PixelOS 17 requires WITH_GMS=true. Remove the WITH_GMS override." >&2
    exit 2
fi
export WITH_GAPPS=true
record_sources=false
if [[ "${1:-}" == --record-sources ]]; then
    record_sources=true
    script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
    shift
fi
if [[ "${ATHENS_STOCK_NFC_BUILD:-}" == true ]]; then
    export OUT_DIR="${OUT_DIR:-out-athens-stock-nfc}"
fi
cd "$TREE"
source build/envsetup.sh
requested_variant="${BUILD_VARIANT:-user}"
breakfast athens "$requested_variant"
if [[ "${TARGET_PRODUCT:-}" != custom_athens || "${TARGET_BUILD_VARIANT:-}" != "$requested_variant" ]]; then
    echo "Could not select custom_athens-$requested_variant (selected ${TARGET_PRODUCT:-unset}-${TARGET_BUILD_VARIANT:-unset})" >&2
    exit 1
fi
if [ "$#" -eq 0 ]; then set -- pixelos; fi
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
