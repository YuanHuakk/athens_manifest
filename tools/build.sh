#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
: "${TREE:?Set TREE to the Project Infinity X source root}"
cd "$TREE"
source "build/envsetup.sh"

export ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD="${ATHENS_SCONFIG_SINGLE_WRITER_TEST_BUILD:-true}"
export ATHENS_MIVK_TEST_BUILD="${ATHENS_MIVK_TEST_BUILD:-true}"
export ATHENS_WLAN_READBACK_TEST_BUILD="${ATHENS_WLAN_READBACK_TEST_BUILD:-true}"
export ATHENS_FREEFORM_BUILD="${ATHENS_FREEFORM_BUILD:-true}"
export ATHENS_APTX_ADAPTIVE_TEST_BUILD="${ATHENS_APTX_ADAPTIVE_TEST_BUILD:-true}"
variant="${BUILD_VARIANT:-user}"
lunch "infinity_athens-$variant"
if [[ "${TARGET_PRODUCT:-}" != infinity_athens || "${TARGET_BUILD_VARIANT:-}" != "$variant" ]]; then
    echo "Could not select infinity_athens-$variant" >&2
    exit 1
fi
if [ "$#" -eq 0 ]; then set -- bacon; fi
m -j"${JOBS:-12}" "$@"
