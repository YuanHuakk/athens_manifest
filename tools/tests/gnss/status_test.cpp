// SPDX-License-Identifier: Apache-2.0
// Exercise the parser against the actual generated AIDL v4 writer, without a GNSS service.
#include <aidl/android/hardware/gnss/IGnssDebug.h>
#include <cassert>

#define XTRA_DB "xtra.sqlite"
#define main gnss_status_main
#include "../../gnss/gnss-status.c"
#undef main

using Debug = aidl::android::hardware::gnss::IGnssDebug;
using Source = aidl::android::hardware::gnss::SatellitePvt::SatelliteEphemerisSource;
using Type = Debug::SatelliteEphemerisType;

static AParcel* encode(const Debug::DebugData& data) {
    AParcel* p = AParcel_create();
    assert(p);
    assert(AParcel_writeInt32(p, 0) == STATUS_OK); // Status header
    assert(ndk::AParcel_writeData(p, data) == STATUS_OK);
    assert(AParcel_setDataPosition(p, 4) == STATUS_OK);
    return p;
}

int main(int argc, char**) {
    if (argc == 2) {
        xtra_history();
        return 0;
    }
    Debug::DebugData d;
    d.position.valid = true;
    d.position.ageSeconds = 98765;
    d.time.timeEstimateMs = 123456789;
    summary s;
    AParcel* p = encode(d);
    assert(summarize(p, &s) && s.records == 0);
    AParcel_delete(p);

    auto add = [&](Type type, Source source, bool available, float age) {
        Debug::SatelliteData sv;
        sv.svid = 87654;
        sv.ephemerisType = type;
        sv.ephemerisSource = source;
        sv.serverPredictionIsAvailable = available;
        sv.serverPredictionAgeSeconds = age;
        d.satelliteDataArray.push_back(sv);
    };
    add(Type::EPHEMERIS, Source::DEMODULATED, false, 0);
    add(Type::EPHEMERIS, Source::SERVER_NORMAL, true, 7200);
    add(Type::EPHEMERIS, Source::SERVER_LONG_TERM, true, 147600);
    add(Type::EPHEMERIS, Source::OTHER, true, NAN);
    add(Type::ALMANAC_ONLY, Source::SERVER_NORMAL, false, 0);
    add(Type::NOT_AVAILABLE, Source::DEMODULATED, true, -1);
    p = encode(d);
    assert(summarize(p, &s) && s.records == 6);
    for (int n : s.sources) assert(n == 1);
    assert(s.predicted == 4 && s.youngest == 120 && s.oldest == 2460);
    // Neither a truncated object nor an overflowing length can supply a partial summary.
    for (int size : {0, 4, AParcel_getDataSize(p) - 12, INT_MAX}) {
        assert(AParcel_setDataPosition(p, 8) == STATUS_OK);
        assert(AParcel_writeInt32(p, size) == STATUS_OK);
        assert(AParcel_setDataPosition(p, 4) == STATUS_OK);
        assert(!summarize(p, &s));
    }
    AParcel_delete(p);

    d.satelliteDataArray.clear();
    add(Type::NOT_AVAILABLE, Source::OTHER, true, INFINITY);
    p = encode(d);
    assert(summarize(p, &s) && s.predicted == 1 && s.oldest == -1);
    AParcel_delete(p);
    puts("AIDL v4 satellite summary checks passed");
}
