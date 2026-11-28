#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
: "${TREE:?Set TREE to the Project Infinity X source root}"
cd "$TREE"
source "build/envsetup.sh"
# Athens feature gates for the accumulated device work. Override with =false to slim a build.
export ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD="${ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD:-true}"
export ATHENS_WLAN_READBACK_TEST_BUILD="${ATHENS_WLAN_READBACK_TEST_BUILD:-true}"
export ATHENS_MIVK_TEST_BUILD="${ATHENS_MIVK_TEST_BUILD:-true}"
export ATHENS_FREEFORM_BUILD="${ATHENS_FREEFORM_BUILD:-true}"
export ATHENS_APTX_ADAPTIVE_TEST_BUILD="${ATHENS_APTX_ADAPTIVE_TEST_BUILD:-true}"
requested_variant="${BUILD_VARIANT:-user}"
requested_product="${PRODUCT:-infinity_athens}"
lunch "$requested_product-$requested_variant"
if [[ "${TARGET_PRODUCT:-}" != "$requested_product" || "${TARGET_BUILD_VARIANT:-}" != "$requested_variant" ]]; then
    echo "Could not select $requested_product-$requested_variant (selected ${TARGET_PRODUCT:-unset}-${TARGET_BUILD_VARIANT:-unset})" >&2
    exit 1
fi
if [ "$#" -eq 0 ]; then set -- bacon; fi
m -j"${JOBS:-12}" "$@"
