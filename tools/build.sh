#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
: "${TREE:?Set TREE to the Project Infinity X source root}"
record_sources=false
if [[ "${1:-}" == --record-sources ]]; then
    record_sources=true
    script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
    shift
fi
cd "$TREE"
requested_variant="${BUILD_VARIANT:-user}"
requested_product="${PRODUCT:-infinity_athens}"
if [[ "$requested_product" == infinity_athens ]]; then
    export WITH_GAPPS="${WITH_GAPPS:-true}"
    case "$WITH_GAPPS" in
        true) ;;
        false) export OUT_DIR="${OUT_DIR:-out-vanilla}" ;;
        *) echo "Set WITH_GAPPS to true or false" >&2; exit 1 ;;
    esac
fi
source "build/envsetup.sh"
# Athens feature gates for the accumulated device work. Override with =false to slim a build.
export ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD="${ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD:-true}"
export ATHENS_WLAN_READBACK_TEST_BUILD="${ATHENS_WLAN_READBACK_TEST_BUILD:-true}"
export ATHENS_MIVK_TEST_BUILD="${ATHENS_MIVK_TEST_BUILD:-true}"
export ATHENS_FREEFORM_BUILD="${ATHENS_FREEFORM_BUILD:-true}"
export ATHENS_APTX_ADAPTIVE_TEST_BUILD="${ATHENS_APTX_ADAPTIVE_TEST_BUILD:-true}"
lunch "$requested_product-$requested_variant"
if [[ "${TARGET_PRODUCT:-}" != "$requested_product" || "${TARGET_BUILD_VARIANT:-}" != "$requested_variant" ]]; then
    echo "Could not select $requested_product-$requested_variant (selected ${TARGET_PRODUCT:-unset}-${TARGET_BUILD_VARIANT:-unset})" >&2
    exit 1
fi
if [ "$#" -eq 0 ]; then set -- bacon; fi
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
