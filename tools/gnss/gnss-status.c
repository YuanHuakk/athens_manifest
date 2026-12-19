// SPDX-License-Identifier: Apache-2.0
// Read-only, single-shot diagnostics for the Athens R5 GNSS action.
#include <android/binder_ibinder.h>
// The AOSP platform header uses this opaque tag as a C++ type name.
typedef struct AServiceManager_NotificationRegistration AServiceManager_NotificationRegistration;
#include <android/binder_manager.h>
#include <android/binder_parcel.h>
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <signal.h>
#include <sqlite3.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#ifndef XTRA_DB
#define XTRA_DB "/data/vendor/location/xtra/xtra.sqlite"
#endif
#define GNSS "android.hardware.gnss.IGnss"

static bool stable_file(struct stat *st) {
    const char *const sidecars[] = {XTRA_DB "-journal", XTRA_DB "-wal", XTRA_DB "-shm"};
    for (size_t i = 0; i < sizeof(sidecars) / sizeof(*sidecars); ++i) {
        if (lstat(sidecars[i], st) == 0 || errno != ENOENT) return false;
    }
    return lstat(XTRA_DB, st) == 0 && S_ISREG(st->st_mode);
}

// The 406 daemon stores decimal Unix seconds in blobs. Reject sentinels and clock skew.
static time_t timestamp(sqlite3_stmt *stmt, int column, time_t now) {
    const unsigned char *data = (const unsigned char *)sqlite3_column_blob(stmt, column);
    int size = sqlite3_column_bytes(stmt, column);
    if (!data || size < 9 || size > 11) return 0;
    if (data[size - 1] == 0) --size;
    time_t t = 0;
    for (int i = 0; i < size; ++i) {
        if (data[i] < '0' || data[i] > '9') return 0;
        t = t * 10 + data[i] - '0';
    }
    return (t >= 946684800 && t <= now && t < UINT32_MAX) ? t : 0;
}

static void print_time(const char *key, time_t t, time_t now) {
    struct tm local;
    char date[16];
    if (t && localtime_r(&t, &local) && strftime(date, sizeof(date), "%m-%dT%H:%M", &local)) {
        printf(" %s=%s %sAge=%ld", key, date, key, (long)((now - t) / 60));
    }
}

static void xtra_history(void) {
    struct stat before, after;
    if (!stable_file(&before)) {
        puts("XTRA history=uncertain");
        return;
    }
    sqlite3 *db = NULL;
    sqlite3_stmt *stmt = NULL;
    const int flags = SQLITE_OPEN_URI | SQLITE_OPEN_READONLY | SQLITE_OPEN_NOFOLLOW |
                      SQLITE_OPEN_PRIVATECACHE | SQLITE_OPEN_NOMUTEX;
    const char *query =
        "SELECT (SELECT value FROM items WHERE name='xtradownloadtime'),"
        "       (SELECT value FROM items WHERE name='xtraintdownloadtime')";
    time_t now = time(NULL), main_time = 0, integrity_time = 0;
    bool ok = sqlite3_open_v2("file:" XTRA_DB "?mode=ro&immutable=1", &db, flags, NULL) == SQLITE_OK &&
              sqlite3_db_readonly(db, "main") == 1 &&
              sqlite3_prepare_v2(db, query, -1, &stmt, NULL) == SQLITE_OK &&
              sqlite3_stmt_readonly(stmt) && sqlite3_step(stmt) == SQLITE_ROW;
    if (ok) {
        main_time = timestamp(stmt, 0, now);
        integrity_time = timestamp(stmt, 1, now);
    }
    sqlite3_finalize(stmt);
    if (db) sqlite3_close(db);
    if (!ok) {
        puts("XTRA history=unavailable");
    } else if (!stable_file(&after) || before.st_dev != after.st_dev || before.st_ino != after.st_ino ||
               before.st_size != after.st_size || before.st_mtim.tv_sec != after.st_mtim.tv_sec ||
               before.st_mtim.tv_nsec != after.st_mtim.tv_nsec || before.st_ctim.tv_sec != after.st_ctim.tv_sec ||
               before.st_ctim.tv_nsec != after.st_ctim.tv_nsec) {
        puts("XTRA history=uncertain");
    } else {
        printf("XTRA history=ok");
        print_time("main", main_time, now);
        print_time("integrity", integrity_time, now);
        putchar('\n');
    }
}

// NDK remote proxies require a class even though this client exports no service.
static void *create(void *data) { return data; }
static void destroy(void *data) { (void)data; }
static binder_status_t reject(AIBinder *binder, transaction_code_t code, const AParcel *in, AParcel *out) {
    (void)binder; (void)code; (void)in; (void)out;
    return STATUS_UNKNOWN_TRANSACTION;
}

static AParcel *query(AIBinder *remote, const char *descriptor, transaction_code_t code) {
    if (!remote) return NULL;
    AIBinder_Class *clazz = AIBinder_Class_define(descriptor, create, destroy, reject);
    AParcel *in = NULL, *reply = NULL;
    AStatus *status = NULL;
    bool ok = clazz && AIBinder_associateClass(remote, clazz) &&
              AIBinder_prepareTransaction(remote, &in) == STATUS_OK &&
              AIBinder_transact(remote, code, &in, &reply, 0) == STATUS_OK &&
              AParcel_readStatusHeader(reply, &status) == STATUS_OK && AStatus_isOk(status);
    if (status) AStatus_delete(status);
    if (ok) return reply;
    if (reply) AParcel_delete(reply);
    return NULL;
}

// AIDL writes a presence marker followed by a byte size including the size word.
static bool object_end(const AParcel *p, int32_t limit, int32_t *end) {
    int32_t present, size;
    if (AParcel_readInt32(p, &present) != STATUS_OK || present != 1) return false;
    int32_t start = AParcel_getDataPosition(p);
    if (start < 0 || start > limit || AParcel_readInt32(p, &size) != STATUS_OK ||
        size < 4 || (size & 3) || size > limit - start) return false;
    *end = start + size;
    return true;
}

struct summary {
    int records, sources[4], predicted, youngest, oldest;
};

// IGnssDebug.DebugData (AIDL v4). Never deserialize PositionDebug, TimeDebug or SV identifiers.
static bool summarize(const AParcel *p, struct summary *s) {
    int32_t end, next, count;
    if (!object_end(p, AParcel_getDataSize(p), &end)) return false;
    for (int i = 0; i < 2; ++i) {
        if (!object_end(p, end, &next) || AParcel_setDataPosition(p, next) != STATUS_OK) return false;
    }
    if (AParcel_readInt32(p, &count) != STATUS_OK || count < 0 || count > 1024 ||
        AParcel_getDataPosition(p) > end) return false;
    *s = (struct summary){.records = count, .sources = {0}, .predicted = 0,
                          .youngest = INT_MAX, .oldest = -1};
    for (int i = 0; i < count; ++i) {
        if (!object_end(p, end, &next)) return false;
        int32_t start = AParcel_getDataPosition(p);
        int32_t type, source, predicted;
        float age;
        // Skip SVID and constellation, then skip health and the broadcast reference age.
        if (next - start < 32 || AParcel_setDataPosition(p, start + 8) != STATUS_OK ||
            AParcel_readInt32(p, &type) != STATUS_OK || AParcel_readInt32(p, &source) != STATUS_OK ||
            AParcel_setDataPosition(p, start + 24) != STATUS_OK ||
            AParcel_readInt32(p, &predicted) != STATUS_OK || (predicted != 0 && predicted != 1) ||
            AParcel_readFloat(p, &age) != STATUS_OK || AParcel_setDataPosition(p, next) != STATUS_OK) {
            return false;
        }
        // EPHEMERIS only. Almanac-only and missing entries are not ephemerides.
        if (type == 0) ++s->sources[source >= 0 && source <= 2 ? source : 3];
        if (predicted) {
            ++s->predicted;
            if (isfinite(age) && age >= 0 && age < (float)INT_MAX) {
                int minutes = (int)age / 60;
                if (minutes < s->youngest) s->youngest = minutes;
                if (minutes > s->oldest) s->oldest = minutes;
            }
        }
    }
    return true;
}

static void chip_cache(void) {
    // Frozen IGnss v4: getExtensionGnssDebug() and IGnssDebug.getDebugData() only.
    AIBinder *gnss = AServiceManager_checkService(GNSS "/default");
    AIBinder *debug = NULL;
    AParcel *extension = query(gnss, GNSS, FIRST_CALL_TRANSACTION + 11);
    AParcel *data = NULL;
    if (extension && AParcel_readStrongBinder(extension, &debug) == STATUS_OK) {
        data = query(debug, GNSS "Debug", FIRST_CALL_TRANSACTION);
    }
    struct summary s;
    if (!data) {
        puts("HAL chip=unavailable");
    } else if (!summarize(data, &s)) {
        puts("HAL chip=invalid");
    } else if (!s.records) {
        puts("HAL chip=empty");
    } else {
        printf("HAL chip=ok broadcast=%d normal=%d extended=%d other=%d predicted=%d",
               s.sources[0], s.sources[1], s.sources[2], s.sources[3], s.predicted);
        if (s.oldest >= 0) printf(" youngest=%d oldest=%d", s.youngest, s.oldest);
        putchar('\n');
    }
    if (data) AParcel_delete(data);
    if (debug) AIBinder_decStrong(debug);
    if (extension) AParcel_delete(extension);
    if (gnss) AIBinder_decStrong(gnss);
}

static void timed_out(int signo) {
    (void)signo;
    _exit(124);
}

int main(void) {
    // Keep the history visible even when a vendor Binder transaction stalls.
    signal(SIGALRM, timed_out);
    alarm(4);
    xtra_history();
    fflush(stdout);
    chip_cache();
    alarm(0);
    return 0;
}
