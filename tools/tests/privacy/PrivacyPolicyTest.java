// SPDX-License-Identifier: Apache-2.0
package com.android.settings.privacy;

import static com.android.settings.privacy.PrivacyControl.*;
import static fixtures.Platform.AppOpsManager.*;
import static fixtures.Platform.NetworkPolicyManager.*;
import static org.junit.Assert.*;

import com.android.settings.R;
import com.android.settings.datausage.NetworkAccessPolicy;
import com.android.settings.privacy.PrivacyAccess.Target;
import fixtures.Platform.*;
import org.infinityx.miuicompat.privacy.MotionPolicy;
import org.junit.Before;
import org.junit.Test;

public final class PrivacyPolicyTest {
    private static final int UID = 10123;
    private static final String PKG = "example.reader";
    private final Context context = new Context();
    private final PackageInfo info = context.pm.install(PKG, UID, 10);
    private final AppOpsManager ops = context.getSystemService(AppOpsManager.class);
    private final NetworkPolicyManager net = context.getSystemService(NetworkPolicyManager.class);
    private final ClipboardReadPolicy clip = new ClipboardReadPolicy(context);
    private PrivacyAccess access;

    @Before public void start() {
        ServiceManager.motion = new ISensorPrivacyManager();
        access = new PrivacyAccess(context);
    }

    private Target read() throws Exception { return access.load(PKG, null); }

    @Test public void restoreExactPackageModeAfterRestart() {
        for (int previous : new int[] {MODE_ALLOWED, MODE_DEFAULT, MODE_FOREGROUND}) {
            ops.mode = previous;
            assertTrue(clip.setBlocked(info, true));
            assertEquals(MODE_IGNORED, ops.mode);
            assertTrue(new ClipboardReadPolicy(context).setBlocked(info, false));
            assertEquals(previous, ops.mode);
            assertFalse(context.prefs.contains(PKG));
        }
    }

    @Test public void respectExternalBlocksUidOverridesAndKeyboard() {
        for (int mode : new int[] {MODE_IGNORED, MODE_ERRORED}) {
            ops.mode = mode;
            assertFalse(clip.setBlocked(info, false));
            assertFalse(clip.setBlocked(info, true));
        }
        ops.mode = MODE_ALLOWED;
        ops.override = MODE_IGNORED;
        assertFalse(clip.setBlocked(info, true));
        ops.override = -1;
        context.ime = PKG + "/.Keyboard";
        assertFalse(clip.setBlocked(info, true));
        assertEquals(0, ops.writes);
        context.ime = null;
        assertTrue(clip.setBlocked(info, true));
        context.ime = PKG + "/.Keyboard";
        assertTrue(clip.setBlocked(info, false));
    }

    @Test public void doNotRestoreAcrossExternalChangeOrReinstall() {
        assertTrue(clip.setBlocked(info, true));
        ops.mode = MODE_ERRORED;
        assertFalse(clip.setBlocked(info, false));
        assertEquals(MODE_ERRORED, ops.mode);
        ops.mode = MODE_ALLOWED;
        assertTrue(clip.setBlocked(info, true));
        assertFalse(clip.setBlocked(context.pm.install(PKG, UID, 11), false));
        assertEquals(MODE_IGNORED, ops.mode);
    }

    @Test public void noFalseSuccessForFailedWrite() throws Exception {
        context.prefs.writable = false;
        assertFalse(clip.setBlocked(info, true));
        assertEquals(0, ops.writes);
        context.prefs.writable = true;
        ops.refuse = true;
        assertFalse(clip.setBlocked(info, true));
        assertFalse(context.prefs.contains(PKG));
        net.refuse = true;
        assertFalse(access.apply(read(), NETWORK[0], 1, false));
        ServiceManager.motion.refuse = true;
        assertFalse(access.apply(read(), SHIELD, MotionPolicy.LAUNCH, false));
    }

    @Test public void rejectFailureDoesNotRevokeMeteredExemption() throws Exception {
        net.flags = POLICY_ALLOW_METERED_BACKGROUND;
        net.refuse = true;
        assertFalse(access.apply(read(), NETWORK[4], 1, false));
        assertEquals(1, net.writes);
        assertEquals(POLICY_ALLOW_METERED_BACKGROUND, net.flags);
    }

    @Test public void sharedUidOnlyHasSingleGroupNetworkEdits() throws Exception {
        Target stale = read();
        context.pm.install("example.partner", UID, 20);
        assertFalse(access.apply(stale, NETWORK[0], 1, false));
        Target shared = read();
        assertArrayEquals(new String[] {"example.partner", PKG}, shared.packages);
        for (PrivacyControl control : all()) {
            assertEquals(R.string.athens_privacy_shared_skip, control.unavailable(shared, true));
            assertFalse(access.apply(shared, control, 1, true));
            if (control.kind != Kind.NETWORK) assertFalse(access.apply(shared, control, 1, false));
        }
        assertEquals(0, net.writes);
        assertTrue(access.apply(shared, NETWORK[0], 1, false));
        assertEquals(POLICY_REJECT_ALL, net.flags);
        context.pm.install("example.admin", UID, 21).applicationInfo.system = true;
        assertFalse(access.apply(read(), NETWORK[0], 0, false));
    }

    @Test public void managedUsersAndPackagesCannotBeChanged() throws Exception {
        context.getSystemService(UserManager.class).apps = true;
        for (PrivacyControl control : all()) assertFalse(access.apply(read(), control, 1, false));
        context.getSystemService(UserManager.class).apps = false;
        context.getSystemService(DevicePolicyManager.class).admin = true;
        assertFalse(access.apply(read(), CLIPBOARD, 1, false));
        assertFalse(access.apply(read(), SHIELD, 1, false));
        assertFalse(access.apply(read(), NETWORK[0], 1, false));
    }

    @Test public void skipSystemInstantAndOtherProfiles() {
        context.pm.install("core", 1000, 1);
        context.pm.install("work", 110123, 1);
        context.pm.install("system", 10124, 1).applicationInfo.system = true;
        context.pm.install("system.update", 10125, 1).applicationInfo.updated = true;
        context.pm.install("instant", 10126, 1).applicationInfo.instant = true;
        assertEquals(1, access.list(SHIELD).size());
        assertEquals(UID, access.list(null).get(0).uid);
    }

    @Test public void userRestrictionsReadOncePerListButAgainForEveryWrite() {
        for (int i = 0; i < 99; ++i) context.pm.install("other" + i, 11000 + i, 1);
        VpnManager vpn = context.getSystemService(VpnManager.class);
        UserManager users = context.getSystemService(UserManager.class);
        var initial = access.list(NETWORK[2]);
        assertEquals(100, initial.size());
        assertEquals(1, users.appChecks);
        assertEquals(1, vpn.checks);
        assertTrue(access.apply(initial.get(0), NETWORK[2], 1, true));
        assertEquals(2, users.appChecks);
        assertEquals(2, vpn.checks);
        net.flags = 0;
        vpn.lockdown = true;
        assertFalse(access.apply(initial.get(1), NETWORK[2], 1, true));
        assertEquals(3, vpn.checks);
        vpn.lockdown = false;
        users.apps = true;
        assertFalse(access.apply(initial.get(2), NETWORK[2], 1, true));
        assertEquals(4, users.appChecks);
        assertEquals(1, net.writes);
        assertTrue(access.list(NETWORK[2]).stream().allMatch(t -> t.managed));
        assertEquals(5, users.appChecks);
        users.apps = false;
        int before = vpn.checks;
        access.list(CLIPBOARD);
        assertEquals(before, vpn.checks);
    }

    @Test public void totalBlockPreservesSubChoicesAndUnrelatedBits() throws Exception {
        net.flags = POLICY_REJECT_WIFI | POLICY_ALLOW_METERED_BACKGROUND | 0x20;
        int before = net.flags;
        assertTrue(access.apply(read(), NETWORK[0], 1, false));
        assertEquals(before | POLICY_REJECT_ALL, net.flags);
        for (int i = 1; i < NETWORK.length; ++i) {
            assertEquals(R.string.athens_privacy_total_off, NETWORK[i].unavailable(read(), false));
        }
        assertTrue(access.apply(read(), NETWORK[0], 0, false));
        assertEquals(before, net.flags);
        assertTrue(access.apply(read(), NETWORK[4], 1, false));
        assertEquals(POLICY_REJECT_WIFI | POLICY_REJECT_METERED_BACKGROUND | 0x20, net.flags);
        assertTrue(access.apply(read(), NETWORK[4], 0, false));
        assertEquals(POLICY_REJECT_WIFI | 0x20, net.flags);
    }

    @Test public void blockTransportChangesDuringLockdownAndHonorMeteredAdmin() throws Exception {
        VpnManager vpn = context.getSystemService(VpnManager.class);
        vpn.lockdown = true;
        for (int i = 1; i <= 3; ++i) assertFalse(access.apply(read(), NETWORK[i], 1, false));
        vpn.lockdown = false;
        vpn.unavailable = true;
        assertTrue(NetworkAccessPolicy.lockdown(context, UID));
        vpn.unavailable = false;
        context.getSystemService(UserManager.class).vpn = true;
        assertTrue(NetworkAccessPolicy.lockdown(context, UID));
        context.meteredAdmin = true;
        assertFalse(access.apply(read(), NETWORK[4], 1, false));
        context.pm.internet = false;
        assertFalse(access.apply(read(), NETWORK[0], 1, false));
        assertEquals(0, net.writes);
    }

    @Test public void previewVpnOnlyAndRevalidateBeforeEdit() throws Exception {
        net.flags = POLICY_REJECT_CELLULAR;
        Target target = read();
        assertEquals(context.getString(R.string.athens_privacy_vpn_only),
                NETWORK[2].preview(context, target, 1));
        net.flags |= POLICY_REJECT_VPN;
        assertFalse(access.apply(target, NETWORK[2], 1, false));
        assertFalse(access.apply(read(), NETWORK[4], 1, false));
        context.pm.install(PKG, UID, 12);
        assertFalse(access.apply(target, SHIELD, 1, false));
        assertFalse(access.apply(target, CLIPBOARD, 1, false));
    }

    @Test public void motionChoiceRoundTripsAndClearOnlyResetsMotion() throws Exception {
        net.flags = POLICY_REJECT_WIFI;
        assertTrue(access.apply(read(), CLIPBOARD, 1, false));
        for (PrivacyControl control : all()) {
            if (control.kind == Kind.NETWORK || control == CLIPBOARD) continue;
            control.title(context);
            for (int i = 0; i < control.choices(context).length; ++i) {
                assertTrue(access.apply(read(), control, i, false));
                assertEquals(i, control.current(read()));
                control.summary(context, read(), false);
            }
            assertFalse(access.apply(read(), control, -1, true));
            assertFalse(access.apply(read(), control, control.choices(context).length, false));
        }
        for (int i = 0; i < MotionPolicy.COUNT; ++i) {
            assertTrue(access.apply(read(), exception(i), 1, false));
        }
        assertEquals(context.getString(R.string.athens_privacy_shield_empty),
                SHIELD.summary(context, read(), false));
        assertTrue(access.apply(read(), SHIELD, MotionPolicy.OFF, false));
        assertTrue(MotionPolicy.excepted(read().motion, 0));
        assertTrue(access.apply(read(), RESET, 0, false));
        assertEquals(0, read().motion);
        assertEquals(POLICY_REJECT_WIFI, net.flags);
        assertEquals(MODE_IGNORED, ops.mode);
    }

    @Test public void unavailableOrPendingMotionCannotMasqueradeAsSuccess() throws Exception {
        ServiceManager.motion.motion = MotionPolicy.UNAPPLIED | MotionPolicy.LAUNCH;
        assertTrue(read().pending);
        assertEquals(MotionPolicy.LAUNCH, read().motion);
        ServiceManager.motion = null;
        access = new PrivacyAccess(context);
        assertFalse(access.apply(read(), SHIELD, 1, true));
        assertTrue(access.apply(read(), NETWORK[1], 1, true));
    }
}
