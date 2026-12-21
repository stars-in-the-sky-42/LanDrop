package com.landrop.host;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.EncodeHintType;
import com.google.zxing.WriterException;
import com.google.zxing.common.BitMatrix;
import com.google.zxing.qrcode.QRCodeWriter;

import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/**
 * Lightweight host control panel.  The actual share/admin pages are opened in
 * the system browser, so this activity only handles permissions, service
 * life-cycle, addresses/QR and convenience actions.
 */
public class MainActivity extends Activity {
    private static final int REQUEST_PERMISSIONS = 1001;
    private static final int API_LOCAL_NETWORK = 37;

    private ScrollView rootView;
    private TextView versionView;
    private TextView statusView;
    private TextView addressView;
    private TextView qrHintView;
    private TextView adminKeyView;
    private ImageView qrImageView;
    private View keyCard;
    private Button toggleButton;
    private Button openShareButton;
    private Button openAdminButton;
    private Button copyKeyButton;
    private Button hotspotButton;
    private Button batteryButton;

    private String lastQrUrl;

    private final HostState.Listener hostStateListener = this::render;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        FolderPicker.init(this);

        rootView = findViewById(R.id.root);
        versionView = findViewById(R.id.versionView);
        statusView = findViewById(R.id.statusView);
        addressView = findViewById(R.id.addressView);
        qrHintView = findViewById(R.id.qrHintView);
        adminKeyView = findViewById(R.id.adminKeyView);
        qrImageView = findViewById(R.id.qrImageView);
        toggleButton = findViewById(R.id.toggleButton);
        openShareButton = findViewById(R.id.openShareButton);
        openAdminButton = findViewById(R.id.openAdminButton);
        copyKeyButton = findViewById(R.id.copyKeyButton);
        hotspotButton = findViewById(R.id.hotspotButton);
        batteryButton = findViewById(R.id.batteryButton);
        keyCard = findViewById(R.id.keyCard);

        applyWindowInsets();
        setVersionText();

        toggleButton.setOnClickListener(view -> toggleService());
        openShareButton.setOnClickListener(view -> openUrl(sharePageUrl()));
        openAdminButton.setOnClickListener(view -> openUrl(adminPageUrl()));
        copyKeyButton.setOnClickListener(view -> copyAdminKey());
        hotspotButton.setOnClickListener(view -> openHotspotSettings());
        batteryButton.setOnClickListener(view -> openBatterySettings());

        render(HostState.current());
    }

    @Override
    protected void onStart() {
        super.onStart();
        HostState.addListener(hostStateListener);
    }

    @Override
    protected void onStop() {
        HostState.removeListener(hostStateListener);
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        HostState.removeListener(hostStateListener);
        super.onDestroy();
    }

    private void applyWindowInsets() {
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            getWindow().setStatusBarColor(Color.TRANSPARENT);
            getWindow().setNavigationBarColor(Color.TRANSPARENT);
            rootView.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
            rootView.requestApplyInsets();
        }
    }

    private void setVersionText() {
        String version = "";
        try {
            version = getPackageManager()
                    .getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception ignored) {
            // The subtitle still makes sense without a version.
        }
        versionView.setText(getString(R.string.subtitle_format, version));
    }

    private void toggleService() {
        HostState.Snapshot state = HostState.current();
        if (state.starting || state.stopping) {
            return;
        }
        if (state.running) {
            stopHostService();
        } else {
            ensurePermissionsAndStart();
        }
    }

    private void ensurePermissionsAndStart() {
        List<String> missing = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            missing.add(android.Manifest.permission.POST_NOTIFICATIONS);
        }
        if (Build.VERSION.SDK_INT >= API_LOCAL_NETWORK
                && checkSelfPermission(android.Manifest.permission.ACCESS_LOCAL_NETWORK)
                != PackageManager.PERMISSION_GRANTED) {
            missing.add(android.Manifest.permission.ACCESS_LOCAL_NETWORK);
        }
        if (!missing.isEmpty()) {
            requestPermissions(missing.toArray(new String[0]), REQUEST_PERMISSIONS);
            return;
        }
        startHostService();
    }

    @Override
    public void onRequestPermissionsResult(
            int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQUEST_PERMISSIONS) {
            return;
        }

        boolean localNetworkOk = Build.VERSION.SDK_INT < API_LOCAL_NETWORK
                || checkSelfPermission(android.Manifest.permission.ACCESS_LOCAL_NETWORK)
                == PackageManager.PERMISSION_GRANTED;
        if (!localNetworkOk) {
            Toast.makeText(this, R.string.local_network_required, Toast.LENGTH_LONG).show();
            return;
        }
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            Toast.makeText(this, R.string.notification_permission_denied, Toast.LENGTH_LONG).show();
        }
        startHostService();
    }

    private void startHostService() {
        Intent intent = new Intent(this, HostService.class);
        intent.setAction(HostService.ACTION_START);
        startForegroundService(intent);
    }

    private void stopHostService() {
        Intent intent = new Intent(this, HostService.class);
        intent.setAction(HostService.ACTION_STOP);
        startService(intent);
    }

    private String sharePageUrl() {
        HostState.Snapshot state = HostState.current();
        if (state.port <= 0) {
            return null;
        }
        return "http://127.0.0.1:" + state.port + "/";
    }

    private String adminPageUrl() {
        HostState.Snapshot state = HostState.current();
        if (state.port <= 0 || state.adminKey == null || state.adminKey.isEmpty()) {
            return null;
        }
        return "http://127.0.0.1:" + state.port + "/admin#key=" + Uri.encode(state.adminKey);
    }

    private void openUrl(String url) {
        if (url == null) {
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (ActivityNotFoundException error) {
            Toast.makeText(this, R.string.browser_unavailable, Toast.LENGTH_SHORT).show();
        }
    }

    private void copyAdminKey() {
        HostState.Snapshot state = HostState.current();
        if (state.adminKey == null || state.adminKey.isEmpty()) {
            return;
        }
        ClipboardManager clipboard = getSystemService(ClipboardManager.class);
        if (clipboard != null) {
            clipboard.setPrimaryClip(ClipData.newPlainText(
                    "LanDrop admin key", state.adminKey));
            Toast.makeText(this, R.string.admin_key_copied, Toast.LENGTH_SHORT).show();
        }
    }

    private void openHotspotSettings() {
        try {
            startActivity(new Intent(Settings.ACTION_WIRELESS_SETTINGS));
        } catch (ActivityNotFoundException error) {
            try {
                startActivity(new Intent(Settings.ACTION_WIFI_SETTINGS));
            } catch (ActivityNotFoundException ignored) {
                Toast.makeText(this, R.string.settings_unavailable, Toast.LENGTH_SHORT).show();
            }
        }
    }

    private void openBatterySettings() {
        try {
            Intent intent = new Intent(
                    Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:" + getPackageName()));
            startActivity(intent);
        } catch (ActivityNotFoundException error) {
            try {
                startActivity(new Intent(
                        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:" + getPackageName())));
            } catch (ActivityNotFoundException ignored) {
                Toast.makeText(this, R.string.settings_unavailable, Toast.LENGTH_SHORT).show();
            }
        }
    }

    private void render(HostState.Snapshot state) {
        if (isFinishing() || isDestroyed()) {
            return;
        }

        boolean available = state.running && state.port > 0 && !state.stopping;
        boolean hasUrl = available && !state.urls.isEmpty();

        if (state.starting) {
            statusView.setText(R.string.status_starting);
            statusView.setTextColor(getColor(R.color.brand));
            toggleButton.setText(R.string.starting_button);
        } else if (state.stopping) {
            statusView.setText(R.string.status_stopping);
            statusView.setTextColor(getColor(R.color.muted));
            toggleButton.setText(R.string.stopping_button);
        } else if (state.error != null) {
            statusView.setText(getString(R.string.status_error_format, state.error));
            statusView.setTextColor(getColor(R.color.danger));
            toggleButton.setText(R.string.start_service);
        } else if (state.running) {
            statusView.setText(R.string.status_running);
            statusView.setTextColor(getColor(R.color.brand));
            toggleButton.setText(R.string.stop_service);
        } else {
            statusView.setText(R.string.status_idle);
            statusView.setTextColor(getColor(R.color.muted));
            toggleButton.setText(R.string.start_service);
        }
        toggleButton.setEnabled(!state.starting && !state.stopping);

        if (hasUrl) {
            addressView.setText(String.join("\n", state.urls));
            qrHintView.setText(R.string.qr_hint);
            qrHintView.setVisibility(View.VISIBLE);
            String primary = state.urls.get(0);
            if (!primary.equals(lastQrUrl)) {
                lastQrUrl = primary;
                qrImageView.setImageBitmap(makeQr(primary));
            }
            qrImageView.setVisibility(View.VISIBLE);
        } else {
            addressView.setText(available
                    ? getString(R.string.no_lan_address)
                    : getString(R.string.address_placeholder));
            qrImageView.setImageDrawable(null);
            qrImageView.setVisibility(View.GONE);
            qrHintView.setText(available
                    ? getString(R.string.no_lan_address)
                    : getString(R.string.qr_waiting));
            qrHintView.setVisibility(View.VISIBLE);
            lastQrUrl = null;
        }

        openShareButton.setEnabled(available);
        openAdminButton.setEnabled(available && state.adminKey != null);
        copyKeyButton.setEnabled(available && state.adminKey != null);
        keyCard.setVisibility(available && state.adminKey != null ? View.VISIBLE : View.GONE);
        adminKeyView.setText(state.adminKey == null ? "" : state.adminKey);
    }

    private Bitmap makeQr(String url) {
        final int size = 600;
        try {
            Map<EncodeHintType, Object> hints = new EnumMap<>(EncodeHintType.class);
            hints.put(EncodeHintType.CHARACTER_SET, "UTF-8");
            hints.put(EncodeHintType.MARGIN, 1);
            BitMatrix matrix = new QRCodeWriter().encode(
                    url, BarcodeFormat.QR_CODE, size, size, hints);
            int[] pixels = new int[size * size];
            for (int y = 0; y < size; y++) {
                int offset = y * size;
                for (int x = 0; x < size; x++) {
                    pixels[offset + x] = matrix.get(x, y) ? 0xFF1B1A17 : 0xFFFFFFFF;
                }
            }
            Bitmap bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
            bitmap.setPixels(pixels, 0, size, 0, 0, size, size);
            return bitmap;
        } catch (WriterException error) {
            return null;
        }
    }

}
