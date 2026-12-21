package com.landrop.host;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.ServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Enumeration;
import java.util.List;
import java.util.Locale;

/**
 * User-started foreground service that owns the embedded LanDrop HTTP server.
 *
 * The Python interpreter and the HTTP server live in this app process.  The
 * service shows an ongoing notification, holds wake/Wi-Fi locks while running,
 * and tears the server down before stopping itself.
 */
public class HostService extends Service {
    private static final String TAG = "LanDropHost";

    public static final String ACTION_START = "com.landrop.host.action.START";
    public static final String ACTION_STOP = "com.landrop.host.action.STOP";

    private static final String CHANNEL_ID = "landrop_host";
    private static final int NOTIFICATION_ID = 1;
    private static final int SERVER_PORT = 8787;
    private static final long MAX_CACHE_BYTES = 10L * 1024L * 1024L * 1024L;

    private final Object stateLock = new Object();

    private volatile boolean starting = false;
    private volatile boolean running = false;
    private volatile boolean stopping = false;
    private volatile boolean stopRequested = false;
    private volatile PyObject module;
    private volatile int port = 0;
    private volatile String adminKey = null;
    private volatile List<String> urls = Collections.emptyList();

    private Thread serverThread;
    private NotificationManager notificationManager;
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;

    @Override
    public void onCreate() {
        super.onCreate();
        FolderPicker.init(this);
        notificationManager = getSystemService(NotificationManager.class);
        createNotificationChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) {
            return START_NOT_STICKY;
        }
        String action = intent.getAction();
        if (ACTION_STOP.equals(action)) {
            requestStop();
            return START_NOT_STICKY;
        }
        if (!ACTION_START.equals(action)) {
            return START_NOT_STICKY;
        }

        synchronized (stateLock) {
            if (!starting && !running) {
                startForegroundCompat(buildNotification(
                        getString(R.string.notification_starting_title),
                        getString(R.string.notification_starting_text)));
                startServerLocked();
            } else {
                startForegroundCompat(buildNotification(
                        currentNotificationTitle(),
                        addressSummary()));
            }
        }
        return START_NOT_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        releaseLocks();
        boolean wasActive;
        synchronized (stateLock) {
            wasActive = starting || running;
            if (wasActive) {
                stopping = true;
                stopRequested = true;
            }
        }
        if (wasActive) {
            if (module != null) {
                new Thread(this::stopPython, "landrop-stop").start();
            }
            HostState.markIdle();
        }
        super.onDestroy();
    }

    /** Caller must hold stateLock. */
    private void startServerLocked() {
        starting = true;
        running = false;
        stopping = false;
        stopRequested = false;
        hostStateStarting();
        acquireLocks();
        serverThread = new Thread(this::runServer, "landrop-server");
        serverThread.start();
    }

    private void hostStateStarting() {
        HostState.markStarting();
    }

    private void runServer() {
        String failure = null;
        try {
            if (!Python.isStarted()) {
                Python.start(new AndroidPlatform(getApplicationContext()));
            }
            Python python = Python.getInstance();
            PyObject mod = python.getModule("android_host");
            module = mod;

            List<String> ips = listLanIps();
            String ipsJson = new JSONArray(ips).toString();
            String dataDir = new File(getFilesDir(), "data").getAbsolutePath();
            String initialState = mod.callAttr(
                    "initialize", dataDir, SERVER_PORT, ipsJson, MAX_CACHE_BYTES).toString();
            JSONObject info = new JSONObject(initialState);

            int startedPort = info.getInt("port");
            String key = info.getString("adminKey");
            List<String> startedUrls = new ArrayList<>();
            JSONArray urlArray = info.optJSONArray("urls");
            if (urlArray != null) {
                for (int i = 0; i < urlArray.length(); i++) {
                    String value = urlArray.optString(i, "");
                    if (!value.isEmpty() && !startedUrls.contains(value)) {
                        startedUrls.add(value);
                    }
                }
            }

            synchronized (stateLock) {
                port = startedPort;
                adminKey = key;
                urls = Collections.unmodifiableList(startedUrls);
                starting = false;
                running = true;
                stopping = false;
            }

            HostState.markRunning(key, startedPort, startedUrls);
            if (isDebuggable()) {
                Log.d(TAG, "server ready port=" + startedPort
                        + " adminKey=" + key + " urls=" + startedUrls);
            }
            updateNotification(
                    getString(R.string.notification_running_title),
                    addressSummary());

            if (stopRequested) {
                new Thread(this::stopPython, "landrop-stop").start();
            }

            // Blocks until a native stop or the admin API shuts the server down.
            mod.callAttr("serve");
        } catch (Throwable error) {
            failure = error.getMessage();
            if (failure == null || failure.trim().isEmpty()) {
                failure = error.getClass().getSimpleName();
            }
            Log.e(TAG, "server failed", error);
        } finally {
            synchronized (stateLock) {
                starting = false;
                running = false;
                stopping = false;
                stopRequested = false;
                port = 0;
                adminKey = null;
                urls = Collections.emptyList();
            }
            module = null;
            if (failure != null) {
                HostState.markError(failure);
            } else {
                HostState.markIdle();
            }
            releaseLocks();
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
        }
    }

    private void requestStop() {
        synchronized (stateLock) {
            if (stopping) {
                return;
            }
            if (!starting && !running) {
                stopSelf();
                return;
            }
            stopping = true;
            stopRequested = true;
        }
        HostState.markStopping();
        if (module != null) {
            new Thread(this::stopPython, "landrop-stop").start();
        }
    }

    private void stopPython() {
        PyObject mod = module;
        if (mod == null) {
            return;
        }
        try {
            mod.callAttr("stop");
        } catch (Throwable error) {
            Log.w(TAG, "Python stop request failed", error);
        }
    }

    private boolean isDebuggable() {
        return (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
    }

    private void acquireLocks() {
        try {
            PowerManager powerManager = getSystemService(PowerManager.class);
            if (powerManager != null) {
                wakeLock = powerManager.newWakeLock(
                        PowerManager.PARTIAL_WAKE_LOCK, "LanDrop:host");
                wakeLock.setReferenceCounted(false);
                wakeLock.acquire();
            }
        } catch (Throwable error) {
            Log.w(TAG, "partial wake lock unavailable", error);
        }
        try {
            WifiManager wifiManager = getApplicationContext().getSystemService(WifiManager.class);
            if (wifiManager != null) {
                wifiLock = wifiManager.createWifiLock(
                        WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "LanDrop:wifi");
                if (wifiLock != null) {
                    wifiLock.setReferenceCounted(false);
                    wifiLock.acquire();
                }
            }
        } catch (Throwable error) {
            Log.w(TAG, "Wi-Fi lock unavailable", error);
        }
    }

    private void releaseLocks() {
        try {
            if (wakeLock != null && wakeLock.isHeld()) {
                wakeLock.release();
            }
        } catch (Throwable error) {
            Log.w(TAG, "partial wake lock release failed", error);
        } finally {
            wakeLock = null;
        }
        try {
            if (wifiLock != null && wifiLock.isHeld()) {
                wifiLock.release();
            }
        } catch (Throwable error) {
            Log.w(TAG, "Wi-Fi lock release failed", error);
        } finally {
            wifiLock = null;
        }
    }

    private List<String> listLanIps() {
        List<String> result = new ArrayList<>();
        try {
            Enumeration<NetworkInterface> interfaces = NetworkInterface.getNetworkInterfaces();
            if (interfaces == null) {
                return result;
            }
            while (interfaces.hasMoreElements()) {
                NetworkInterface networkInterface = interfaces.nextElement();
                String name = networkInterface.getName() == null
                        ? "" : networkInterface.getName().toLowerCase(Locale.ROOT);
                if (!networkInterface.isUp() || networkInterface.isLoopback()
                        || isCellularOrVirtual(name)) {
                    continue;
                }
                for (InterfaceAddress interfaceAddress : networkInterface.getInterfaceAddresses()) {
                    InetAddress address = interfaceAddress.getAddress();
                    if (!(address instanceof Inet4Address) || address.isLoopbackAddress()
                            || address.isLinkLocalAddress()) {
                        continue;
                    }
                    String ip = address.getHostAddress();
                    if (ip != null && !result.contains(ip)) {
                        result.add(ip);
                    }
                }
            }
        } catch (SocketException error) {
            Log.w(TAG, "could not enumerate network interfaces", error);
        }
        Collections.sort(result);
        return result;
    }

    private static boolean isCellularOrVirtual(String name) {
        return name.startsWith("rmnet") || name.startsWith("ccmni")
                || name.startsWith("pdp") || name.startsWith("tun")
                || name.startsWith("ppp") || name.startsWith("dummy")
                || name.startsWith("sit") || name.startsWith("ip6tnl");
    }

    private String addressSummary() {
        List<String> current = urls;
        if (current.isEmpty()) {
            return getString(R.string.notification_no_address);
        }
        return String.join("  ", current);
    }

    private String currentNotificationTitle() {
        HostState.Snapshot state = HostState.current();
        if (state.starting) {
            return getString(R.string.notification_starting_title);
        }
        if (state.stopping) {
            return getString(R.string.notification_stopping_title);
        }
        return getString(R.string.notification_running_title);
    }

    private void createNotificationChannel() {
        if (notificationManager == null) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID,
                getString(R.string.channel_name),
                NotificationManager.IMPORTANCE_LOW);
        channel.setDescription(getString(R.string.channel_description));
        channel.setShowBadge(false);
        notificationManager.createNotificationChannel(channel);
    }

    private Notification buildNotification(String title, String text) {
        Intent openIntent = new Intent(this, MainActivity.class);
        openIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent openPending = PendingIntent.getActivity(
                this, 0, openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Intent stopIntent = new Intent(this, HostService.class);
        stopIntent.setAction(ACTION_STOP);
        PendingIntent stopPending = PendingIntent.getService(
                this, 1, stopIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Notification.Builder builder = new Notification.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_landrop)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setShowWhen(false)
                .setCategory(Notification.CATEGORY_SERVICE)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setContentIntent(openPending)
                .addAction(0, getString(R.string.stop_action), stopPending);
        if (Build.VERSION.SDK_INT >= 31) {
            builder.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        }
        return builder.build();
    }

    private void updateNotification(String title, String text) {
        if (notificationManager == null) {
            return;
        }
        try {
            notificationManager.notify(NOTIFICATION_ID, buildNotification(title, text));
        } catch (Throwable error) {
            Log.w(TAG, "could not update notification", error);
        }
    }

    private void startForegroundCompat(Notification notification) {
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIFICATION_ID, notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
    }
}
