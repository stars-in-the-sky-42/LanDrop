package com.landrop.host;

import android.os.Handler;
import android.os.Looper;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Process-local state shared by the host service and the control activity.
 *
 * The server deliberately does not persist shares.  Likewise this state is
 * intentionally in memory only: a fresh process always starts with "idle".
 */
public final class HostState {
    public interface Listener {
        void onHostState(Snapshot snapshot);
    }

    public static final class Snapshot {
        public final boolean starting;
        public final boolean running;
        public final boolean stopping;
        public final String error;
        public final String adminKey;
        public final int port;
        public final List<String> urls;

        private Snapshot(
                boolean starting,
                boolean running,
                boolean stopping,
                String error,
                String adminKey,
                int port,
                List<String> urls
        ) {
            this.starting = starting;
            this.running = running;
            this.stopping = stopping;
            this.error = error;
            this.adminKey = adminKey;
            this.port = port;
            this.urls = Collections.unmodifiableList(new ArrayList<>(urls));
        }
    }

    private static final Listener[] NO_LISTENERS = new Listener[0];
    private static final CopyOnWriteArrayList<Listener> LISTENERS = new CopyOnWriteArrayList<>();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static volatile Snapshot CURRENT = new Snapshot(
            false, false, false, null, null, 0, Collections.emptyList());

    private HostState() {
    }

    public static Snapshot current() {
        return CURRENT;
    }

    public static void addListener(Listener listener) {
        LISTENERS.addIfAbsent(listener);
        MAIN.post(() -> listener.onHostState(CURRENT));
    }

    public static void removeListener(Listener listener) {
        LISTENERS.remove(listener);
    }

    public static void markStarting() {
        update(new Snapshot(true, false, false, null, null, 0, Collections.emptyList()));
    }

    public static void markRunning(String adminKey, int port, List<String> urls) {
        update(new Snapshot(false, true, false, null, adminKey, port, urls));
    }

    public static void markStopping() {
        Snapshot current = CURRENT;
        update(new Snapshot(false, current.running, true, null,
                current.adminKey, current.port, current.urls));
    }

    public static void markError(String error) {
        update(new Snapshot(false, false, false, error, null, 0, Collections.emptyList()));
    }

    public static void markIdle() {
        update(new Snapshot(false, false, false, null, null, 0, Collections.emptyList()));
    }

    private static void update(Snapshot next) {
        CURRENT = next;
        MAIN.post(() -> {
            for (Listener listener : LISTENERS.toArray(NO_LISTENERS)) {
                listener.onHostState(next);
            }
        });
    }
}
