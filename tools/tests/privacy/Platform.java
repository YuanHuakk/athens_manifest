// SPDX-License-Identifier: Apache-2.0
package fixtures;

import com.android.settings.R;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Host-only framework boundaries. No permission, role or policy decisions live in these fakes. */
public final class Platform {
    public static class Context {
        public static final int MODE_PRIVATE = 0, RECEIVER_NOT_EXPORTED = 1;
        private final Map<String, BroadcastReceiver> receivers = new HashMap<>();
        public void registerReceiverAsUser(BroadcastReceiver receiver, int user, IntentFilter filter,
                Object permission, Handler handler, int flags) {
            for (String action : filter.actions) receivers.put(action, receiver);
        }
        public void broadcast(String action) {
            receivers.get(action).onReceive(this, new Intent(action));
            SystemClock.flush();
        }
        public final PackageManager pm = new PackageManager();
        public final SharedPreferences prefs = new SharedPreferences();
        public final Map<Class<?>, Object> services = new HashMap<>();
        public Context() {
            for (Object service : List.of(new NetworkPolicyManager(), new VpnManager(),
                    new AppOpsManager(), new DevicePolicyManager(), new UserManager(),
                    new PowerManager(), new KeyguardManager())) {
                services.put(service.getClass(), service);
            }
        }
        public <T> T getSystemService(Class<T> type) { return type.cast(services.get(type)); }
        public static final String SENSOR_PRIVACY_SERVICE = "sensor_privacy";
        public Context createDeviceProtectedStorageContext() { return this; }
        public Context getApplicationContext() { return this; }
        public Context getContentResolver() { return this; }
        public PackageManager getPackageManager() { return pm; }
        public SharedPreferences getSharedPreferences(String name, int mode) { return prefs; }
        public String getString(int id, Object... args) { return Integer.toString(id); }
        public Context getResources() { return this; }
        public String[] getStringArray(int id) { return R.items(id); }
        public String ime;
        public boolean meteredAdmin;
    }

    public static class SharedPreferences {
        final Map<String, String> data = new HashMap<>();
        public boolean writable = true;
        public boolean contains(String key) { return data.containsKey(key); }
        public String getString(String key, String dflt) { return data.getOrDefault(key, dflt); }
        public SharedPreferences edit() { return this; }
        public SharedPreferences putString(String key, String value) { data.put(key, value); return this; }
        public SharedPreferences remove(String key) { data.remove(key); return this; }
        public void apply() {}
        public boolean commit() { return writable; }
    }

    public static class AppOpsManager {
        public static final int OP_READ_CLIPBOARD = 29, MODE_ALLOWED = 0, MODE_IGNORED = 1,
                MODE_ERRORED = 2, MODE_DEFAULT = 3, MODE_FOREGROUND = 4;
        public static final String OPSTR_READ_CLIPBOARD = "android:read_clipboard";
        public int mode = MODE_ALLOWED, override = -1, writes;
        public boolean refuse;
        public record OpEntry(int getOp, int getMode) {}
        public record PackageOps(List<OpEntry> getOps) {}
        public static int opToDefaultMode(int op) { return MODE_ALLOWED; }
        public List<PackageOps> getOpsForPackage(int uid, String pkg, int[] ops) {
            return mode == MODE_ALLOWED ? null
                    : List.of(new PackageOps(List.of(new OpEntry(OP_READ_CLIPBOARD, mode))));
        }
        public int checkOpRawNoThrow(String op, int uid, String pkg, String tag) {
            if (!OPSTR_READ_CLIPBOARD.equals(op)) throw new AssertionError(op);
            return override < 0 ? mode : override;
        }
        public void setMode(int op, int uid, String pkg, int value) {
            if (op != OP_READ_CLIPBOARD) throw new AssertionError(op);
            writes++;
            if (!refuse) mode = value;
        }
    }

    public static class NetworkPolicyManager {
        public static final int POLICY_REJECT_ALL = 0x40000, POLICY_REJECT_WIFI = 0x8000,
                POLICY_REJECT_CELLULAR = 0x10000, POLICY_REJECT_VPN = 0x20000,
                POLICY_ALLOW_METERED_BACKGROUND = 4, POLICY_REJECT_METERED_BACKGROUND = 1,
                POLICY_LOCKDOWN_VPN = POLICY_REJECT_WIFI | POLICY_REJECT_CELLULAR,
                POLICY_LOCKDOWN_VPN_MASK = POLICY_LOCKDOWN_VPN | POLICY_REJECT_VPN;
        public int flags, writes;
        public boolean refuse;
        public int getUidPolicy(int uid) { return flags; }
        public void addUidPolicy(int uid, int flag) { if (!refuse) flags |= flag; writes++; }
        public void removeUidPolicy(int uid, int flag) { if (!refuse) flags &= ~flag; writes++; }
    }

    public static class VpnManager {
        public boolean lockdown, unavailable;
        public int checks;
        public boolean isVpnLockdownEnabled(int user) {
            checks++;
            if (unavailable) throw new SecurityException();
            return lockdown;
        }
    }

    public static class Settings {
        public static class Secure {
            public static final String DEFAULT_INPUT_METHOD = "ime";
            public static String getString(Context context, String key) { return context.ime; }
        }
    }
    public record ComponentName(String getPackageName) {
        public static ComponentName unflattenFromString(String name) {
            return new ComponentName(name.split("/")[0]);
        }
    }
    public static class DevicePolicyManager {
        public boolean admin;
        public boolean packageHasActiveAdmins(String pkg, int... user) { return admin; }
    }
    public static class RestrictedLockUtilsInternal {
        public static Object checkIfMeteredDataUsageUserControlDisabled(Context c, String pkg, int u) {
            return c.meteredAdmin ? c : null;
        }
    }
    public static class UserManager {
        public static final String DISALLOW_CONFIG_VPN = "vpn", DISALLOW_APPS_CONTROL = "apps";
        public boolean apps, vpn;
        public int[] getEnabledProfileIds(int user) { return new int[] { user }; }
        public boolean isUserUnlocked(int user) { return true; }
        public int appChecks;
        public boolean hasUserRestriction(String key) { appChecks++; return apps; }
        public boolean hasUserRestrictionForUser(String key, int user) {
            return DISALLOW_APPS_CONTROL.equals(key) ? apps : vpn;
        }
    }
    public static class UserHandle {
        public static final int ALL = -1;
        public static int of(int user) { return user; }
        public static int getAppId(int uid) { return uid % 100000; }
        public static int myUserId() { return 0; }
        public static int getUserId(int uid) { return uid / 100000; }
        public static int getUserHandleForUid(int uid) { return getUserId(uid); }
        public static boolean isApp(int uid) { return uid % 100000 >= 10000; }
    }
    public static class Manifest {
        public static class permission { public static final String INTERNET = "internet"; }
    }
    public static class PackageManager {
        public static final int PERMISSION_GRANTED = 0, MATCH_DIRECT_BOOT_AWARE = 1,
                MATCH_DIRECT_BOOT_UNAWARE = 2;
        public static class NameNotFoundException extends Exception {
            private static final long serialVersionUID = 1;
            public NameNotFoundException(String name) { super(name); }
        }
        public final Map<String, PackageInfo> apps = new HashMap<>();
        public boolean internet = true;
        public int checkPermission(String name, String pkg) { return internet ? 0 : -1; }
        public List<PackageInfo> getInstalledPackages(int flags) { return List.copyOf(apps.values()); }
        public String[] getPackagesForUid(int uid) {
            return apps.values().stream().filter(p -> p.applicationInfo.uid == uid)
                    .map(p -> p.packageName).toArray(String[]::new);
        }
        public PackageInfo getPackageInfo(String pkg, int flags) throws NameNotFoundException {
            if (!apps.containsKey(pkg)) throw new NameNotFoundException(pkg);
            return apps.get(pkg);
        }
        public ApplicationInfo getApplicationInfo(String pkg, int flags) throws NameNotFoundException {
            return getPackageInfo(pkg, flags).applicationInfo;
        }
        public PackageInfo getPackageInfoAsUser(String pkg, int flags, int user)
                throws NameNotFoundException {
            if (flags != (MATCH_DIRECT_BOOT_AWARE | MATCH_DIRECT_BOOT_UNAWARE)) {
                throw new AssertionError("Direct boot lookup incomplete");
            }
            PackageInfo info = getPackageInfo(pkg, flags);
            if (user != UserHandle.getUserId(info.applicationInfo.uid)) throw new AssertionError(pkg);
            return info;
        }
        public PackageInfo install(String pkg, int uid, long time) {
            PackageInfo info = new PackageInfo(pkg, new ApplicationInfo(pkg, uid), time);
            apps.put(pkg, info);
            return info;
        }
    }
    public static class PackageInfo {
        public final String packageName;
        public final ApplicationInfo applicationInfo;
        public final long firstInstallTime;
        PackageInfo(String pkg, ApplicationInfo app, long time) {
            packageName = pkg;
            applicationInfo = app;
            firstInstallTime = time;
        }
    }
    public static class ApplicationInfo {
        public static final int SAFE_LABEL_FLAG_TRIM = 1, SAFE_LABEL_FLAG_FIRST_LINE = 2;
        public final int uid;
        public final String packageName;
        public boolean system, updated, instant;
        ApplicationInfo(String name, int id) { packageName = name; uid = id; }
        public boolean isSystemApp() { return system; }
        public boolean isUpdatedSystemApp() { return updated; }
        public boolean isInstantApp() { return instant; }
        public String loadSafeLabel(PackageManager pm, int w, int flags) { return packageName; }
    }

    public static class Drawable {}
    public static class Utils {
        public static Drawable getBadgedIcon(Context c, ApplicationInfo app) { return null; }
    }
    public static class AppIconCacheManager {
        public static AppIconCacheManager getInstance() { return new AppIconCacheManager(); }
        public Drawable get(String name, int uid) { return null; }
        public void put(String name, int uid, Drawable icon) {}
    }
    public static class RemoteException extends Exception { private static final long serialVersionUID = 1; }
    public static class ServiceManager {
        public static ISensorPrivacyManager motion;
        public static ISensorPrivacyManager getService(String key) { return motion; }
    }
    public static class ISensorPrivacyManager {
        public long motion;
        public boolean refuse;
        public static class Stub {
            public static ISensorPrivacyManager asInterface(ISensorPrivacyManager m) { return m; }
        }
        public long getAthensMotionPolicy(String pkg, int uid) throws RemoteException { return motion; }
        public boolean setAthensMotionPolicy(String pkg, int uid, long value) throws RemoteException {
            if (!refuse) motion = value;
            return true;
        }
    }

    public static class Environment {
        public static File getDataSystemDeDirectory(int user) { return new File("user-" + user); }
    }
    public static class AtomicFile {
        private final File file;
        public static boolean fail, loseRename;
        public AtomicFile(File target) { file = target; }
        public FileInputStream openRead() throws IOException { return new FileInputStream(file); }
        public FileOutputStream startWrite() throws IOException {
            if (fail) throw new IOException("test");
            file.getParentFile().mkdirs();
            return new FileOutputStream(loseRename ? new File(file.getPath() + ".new") : file);
        }
        public void failWrite(FileOutputStream out) {}
        public void finishWrite(FileOutputStream out) throws IOException { out.close(); }
    }
    public static class SparseArray<T> extends HashMap<Integer, T> {
        public Integer keyAt(int i) { return List.copyOf(keySet()).get(i); }
        public T valueAt(int i) { return get(keyAt(i)); }
        public void removeAt(int i) { remove(keyAt(i)); }
        private static final long serialVersionUID = 1;
    }
    public static class Slog { public static void w(String tag, String message, Object... args) {} }

    public static class SystemClock {
        static long now, counter;
        private record Job(long at, long sequence, Runnable task) implements Comparable<Job> {
            public int compareTo(Job other) {
                int c = Long.compare(at, other.at);
                return c == 0 ? Long.compare(sequence, other.sequence) : c;
            }
        }
        private static final java.util.PriorityQueue<Job> QUEUE = new java.util.PriorityQueue<>();
        public static void reset() { QUEUE.clear(); now = 0; }
        public static long elapsedRealtime() { return now; }
        public static void flush() { advance(0); }
        public static void advance(long ms) {
            long end = now + ms;
            while (!QUEUE.isEmpty() && QUEUE.peek().at <= end) {
                Job job = QUEUE.remove();
                now = job.at;
                job.task.run();
            }
            now = end;
        }
    }
    public static class Handler {
        public Handler(Object looper) {}
        public boolean post(Runnable job) { return postDelayed(job, 0); }
        public boolean postDelayed(Runnable job, long delay) {
            SystemClock.QUEUE.add(new SystemClock.Job(SystemClock.now + delay,
                    SystemClock.counter++, job));
            return true;
        }
        public void removeCallbacks(Runnable job) { SystemClock.QUEUE.removeIf(j -> j.task == job); }
        public boolean runWithScissors(Runnable job, long ms) {
            post(job);
            SystemClock.flush();
            return true;
        }
    }
    public static class PowerManager {
        public boolean interactive = true;
        public boolean isInteractive() { return interactive; }
    }
    public static class KeyguardManager {
        public boolean locked;
        public int profileLocked = -1;
        public boolean isKeyguardLocked() { return locked; }
        public boolean isDeviceLocked(int user) { return profileLocked == user; }
    }
    public static class ActivityManager {
        public static int current;
        public static int getCurrentUser() { return current; }
    }
    public static class LocalServices {
        public static Object service;
        public static <T> T getService(Class<T> type) { return type.cast(service); }
    }
    public static class DisplayThread {
        public static DisplayThread get() { return new DisplayThread(); }
        public Object getLooper() { return this; }
    }
    public static class IoThread { public static Handler getHandler() { return new Handler(null); } }
    public static class Binder {
        public static int caller;
        public static int getCallingUid() { return caller; }
        public static long clearCallingIdentity() { return 0; }
        public static void restoreCallingIdentity(long ignored) {}
    }
    public static class Process { public static final int SYSTEM_UID = 1000; }
    public static class SparseBooleanArray {
        final Map<Integer, Boolean> states = new HashMap<>();
        public boolean get(int key) { return states.getOrDefault(key, false); }
        public void put(int key, boolean value) { states.put(key, value); }
        public void delete(int key) { states.remove(key); }
        public int indexOfKey(int key) { return states.containsKey(key) ? 0 : -1; }
    }
    public record Intent(String getAction) {
        public static final String ACTION_SCREEN_OFF = "off", ACTION_SCREEN_ON = "on",
                ACTION_DEVICE_LOCKED_CHANGED = "lock", ACTION_USER_UNLOCKED = "unlock",
                ACTION_USER_PRESENT = "present", ACTION_USER_SWITCHED = "switch",
                ACTION_PROFILE_ACCESSIBLE = "open", ACTION_PROFILE_INACCESSIBLE = "close",
                ACTION_PACKAGE_REMOVED = "remove", ACTION_PACKAGE_ADDED = "add",
                EXTRA_REPLACING = "replacing", EXTRA_UID = "uid";
        public boolean getBooleanExtra(String key, boolean dflt) { return dflt; }
        public int getIntExtra(String key, int dflt) { return dflt; }
        public java.net.URI getData() { return null; }
    }
    public static class IntentFilter {
        final java.util.Set<String> actions = new java.util.HashSet<>();
        public IntentFilter() {}
        public IntentFilter(String action) { actions.add(action); }
        public void addAction(String action) { actions.add(action); }
        public void addDataScheme(String schema) {}
    }
    public abstract static class BroadcastReceiver {
        public abstract void onReceive(Context context, Intent intent);
    }
}
