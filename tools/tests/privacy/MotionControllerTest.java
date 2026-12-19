// SPDX-License-Identifier: Apache-2.0
package com.android.server.sensors;

import static fixtures.Platform.SystemClock.*;
import static org.infinityx.miuicompat.privacy.MotionPolicy.*;
import static org.junit.Assert.*;

import fixtures.Platform.*;
import org.junit.Before;
import org.junit.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

public final class MotionControllerTest {
    private static final int A = 10123, B = 10124, OTHER = 1010123;
    private static final String APP = "example.reader";
    private final Context context = new Context();
    private final Map<Integer, Long> masks = new HashMap<>();
    private boolean failed;
    private int calls;
    private final AthensMotionController controller =
            new AthensMotionController(context, (uid, mask, retain) -> {
                masks.put(uid, mask);
                calls++;
                return !failed;
            });

    @Before public void setUp() throws Exception {
        reset();
        Binder.caller = 1000;
        ActivityManager.current = 0;
        AtomicFile.fail = AtomicFile.loseRename = false;
        context.pm.install(APP, A, 11);
        context.pm.install("second", B, 12);
        context.pm.install("other", OTHER, 13);
        LocalServices.service = controller;
        controller.systemReady();
        for (int user : new int[] {0, 10}) {
            Path dir = Environment.getDataSystemDeDirectory(user).toPath();
            Files.createDirectories(dir);
            Files.writeString(dir.resolve("athens-motion.properties"), "");
            controller.startUser(user);
        }
        flush();
    }

    private void visible(int uid, boolean show) {
        AthensMotionController.visibilityChanged(uid, show, false);
        flush();
    }

    private boolean blocked(int uid) { return masks.getOrDefault(uid, 0L) != 0; }

    @Test public void clockStartsOnVisibilityAndRearmsAfterBackground() {
        assertTrue(controller.setPolicy(APP, A, LAUNCH));
        assertFalse(blocked(A));
        AthensMotionController.prepareLaunch(A);
        flush();
        assertTrue(blocked(A));
        advance(1400);
        visible(A, true);
        advance(2000);
        visible(A, false);
        advance(300);
        visible(A, true);
        advance(5699);
        assertTrue(blocked(A));
        advance(1);
        assertFalse(blocked(A));
        visible(A, false);
        advance(501);
        visible(A, true);
        assertTrue(blocked(A));
        AthensMotionController.visibilityChanged(A, false, true);
        flush();
        assertFalse(blocked(A));
    }

    @Test public void lockScreenAndProfileAffectVisibleOnlyRules() {
        KeyguardManager keyguard = context.getSystemService(KeyguardManager.class);
        PowerManager power = context.getSystemService(PowerManager.class);
        assertTrue(controller.setPolicy("second", B, withGroup(0, 0, VISIBLE)));
        assertTrue(blocked(B));
        visible(B, true);
        assertFalse(blocked(B));
        keyguard.locked = true;
        context.broadcast(Intent.ACTION_DEVICE_LOCKED_CHANGED);
        assertTrue(blocked(B));
        keyguard.locked = false;
        context.broadcast(Intent.ACTION_USER_PRESENT);
        assertFalse(blocked(B));
        power.interactive = false;
        context.broadcast(Intent.ACTION_SCREEN_OFF);
        assertTrue(blocked(B));
        power.interactive = true;
        context.broadcast(Intent.ACTION_SCREEN_ON);
        assertFalse(blocked(B));
        keyguard.profileLocked = 0;
        context.broadcast(Intent.ACTION_PROFILE_INACCESSIBLE);
        assertTrue(blocked(B));
        keyguard.profileLocked = -1;
        context.broadcast(Intent.ACTION_PROFILE_ACCESSIBLE);
        assertFalse(blocked(B));
    }

    @Test public void lateUserSwitchCannotCancelIncomingShield() {
        assertTrue(controller.setPolicy(APP, A, LAUNCH));
        visible(A, true);
        Binder.caller = 1001000;
        assertTrue(controller.setPolicy("other", OTHER, LAUNCH));
        ActivityManager.current = 10;
        visible(OTHER, true);
        advance(200);
        context.broadcast(Intent.ACTION_USER_SWITCHED);
        assertFalse(blocked(A));
        assertTrue(blocked(OTHER));
        advance(7799);
        assertTrue(blocked(OTHER));
        advance(1);
        assertFalse(blocked(OTHER));
        controller.stopUser(10);
        flush();
        assertEquals(UNAVAILABLE, controller.getPolicy("other", OTHER));
    }

    @Test public void failedNativeTransitionRetriesAndRecoveryClearsFlag() {
        long policy = withGroup(0, 0, VISIBLE);
        assertTrue(controller.setPolicy(APP, A, policy));
        visible(A, true);
        failed = true;
        visible(A, false);
        int start = calls;
        advance(1000);
        assertEquals(3, calls - start);
        assertEquals(policy | UNAPPLIED, controller.getPolicy(APP, A));
        failed = false;
        visible(A, true);
        assertEquals(policy, controller.getPolicy(APP, A));
        assertTrue(controller.setPolicy(APP, A, 0));
        assertFalse(blocked(A));
    }

    @Test public void rejectThirdPartyCrossUserAndDisallowedWrites() {
        Binder.caller = A;
        try {
            controller.setPolicy(APP, A, ALWAYS);
            fail("non-system caller");
        } catch (SecurityException expected) {}
        Binder.caller = 1000;
        try {
            controller.getPolicy("other", OTHER);
            fail("cross-user read");
        } catch (SecurityException expected) {}
        context.getSystemService(UserManager.class).apps = true;
        assertFalse(controller.setPolicy(APP, A, LAUNCH));
    }
}
