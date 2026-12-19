// SPDX-License-Identifier: Apache-2.0
package com.android.server.sensors;

import static org.infinityx.miuicompat.privacy.MotionPolicy.*;
import static org.junit.Assert.*;

import fixtures.Platform.*;
import org.junit.Before;
import org.junit.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

public final class MotionStoreTest {
    private static final int UID = 10123;
    private static final String PKG = "example.reader";
    private final Context context = new Context();
    private final Map<Integer, Long> current = new HashMap<>();
    private boolean failAck;
    private final MotionPolicyStore store = new MotionPolicyStore(context, (uid, policy, wait) -> {
        current.put(uid, policy);
        return !wait || !failAck;
    });

    @Before public void start() throws Exception {
        AtomicFile.fail = false;
        AtomicFile.loseRename = false;
        // Entire test suite runs inside the host runner's disposable working directory.
        for (int user : new int[] {0, 10}) {
            Path dir = Environment.getDataSystemDeDirectory(user).toPath();
            Files.createDirectories(dir);
            Files.writeString(dir.resolve("athens-motion.properties"), "");
        }
        context.pm.install(PKG, UID, 11);
        store.startUser(0);
    }

    private void restart() {
        store.stopUser(0);
        current.clear();
        store.startUser(0);
    }

    @Test public void loadBeforeUnlockAndDropReinstalledIdentity() {
        assertTrue(store.set(PKG, UID, LAUNCH));
        restart();
        assertEquals(LAUNCH, current.get(UID).longValue());
        context.pm.install(PKG, UID, 12);
        restart();
        assertTrue(current.isEmpty());
        assertEquals(0, store.get(PKG, UID));
    }

    @Test public void failedAckOrPersistenceRestoresOldPolicy() {
        assertTrue(store.set(PKG, UID, ALWAYS));
        failAck = true;
        assertFalse(store.set(PKG, UID, LAUNCH));
        assertEquals(ALWAYS, current.get(UID).longValue());
        failAck = false;
        AtomicFile.fail = true;
        assertFalse(store.set(PKG, UID, 0));
        assertEquals(ALWAYS, current.get(UID).longValue());
        assertEquals(ALWAYS, store.get(PKG, UID));
        restart();
        assertEquals(ALWAYS, store.get(PKG, UID));
    }

    @Test public void silentFileRenameFailureDoesNotReportSuccess() {
        assertTrue(store.set(PKG, UID, LAUNCH));
        AtomicFile.loseRename = true;
        assertFalse(store.set(PKG, UID, ALWAYS));
        assertEquals(LAUNCH, current.get(UID).longValue());
        restart();
        assertEquals(LAUNCH, store.get(PKG, UID));
    }

    @Test public void stopRemovalAndSharedMembership() {
        assertTrue(store.set(PKG, UID, LAUNCH));
        store.packageChanged(UID, "different", true);
        assertEquals(LAUNCH, store.get(PKG, UID));
        context.pm.install("example.sibling", UID, 23);
        store.packageChanged(UID, "example.sibling", false);
        assertEquals(0, current.get(UID).longValue());
        assertEquals(UNAVAILABLE, store.get(PKG, UID));
        context.pm.apps.remove("example.sibling");
        restart();
        assertEquals(0, store.get(PKG, UID));
        assertTrue(store.set(PKG, UID, LAUNCH));
        store.packageChanged(UID, PKG, true);
        assertEquals(0, current.get(UID).longValue());
        store.stopUser(0);
        assertFalse(store.set(PKG, UID, LAUNCH));
    }

    @Test public void rejectInvalidUserSystemAndAdmin() {
        assertFalse(store.set(PKG, UID, UNAPPLIED));
        assertFalse(store.set(PKG, UID, 3));
        assertFalse(store.set(PKG, UID + 1, LAUNCH));
        assertFalse(store.set(PKG, 1000, LAUNCH));
        assertFalse(store.set("other", UID, LAUNCH));
        context.getSystemService(DevicePolicyManager.class).admin = true;
        assertFalse(store.set(PKG, UID, LAUNCH));
        context.getSystemService(DevicePolicyManager.class).admin = false;
        context.pm.apps.get(PKG).applicationInfo.system = true;
        assertFalse(store.set(PKG, UID, LAUNCH));
        assertTrue(current.isEmpty());
    }

    @Test public void differentUsersHaveIndependentFiles() {
        int work = 1000000 + UID;
        context.pm.install("example.work", work, 21);
        store.startUser(10);
        assertTrue(store.set("example.work", work, ALWAYS));
        assertTrue(store.set(PKG, UID, LAUNCH));
        store.stopUser(10);
        restart();
        assertEquals(LAUNCH, store.get(PKG, UID));
        assertEquals(UNAVAILABLE, store.get("example.work", work));
        store.startUser(10);
        assertEquals(ALWAYS, store.get("example.work", work));
    }
}
