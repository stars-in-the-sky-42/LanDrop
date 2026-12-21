package com.landrop.host;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.provider.DocumentsContract;
import android.util.Log;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Set;

/**
 * Native Android folder picking for the Android host.
 *
 * <p>Android browsers do not expose a usable directory picker to web pages: a
 * {@code webkitdirectory} input falls back to the normal file chooser and the
 * resulting {@code File} objects carry no path information.  When the page is
 * served by this app to the phone's own browser, the page therefore asks the
 * Python server (via {@code /api/shares/from-android-folder}) and the server
 * calls into this class.  We open the system Storage Access Framework tree
 * picker ({@code ACTION_OPEN_DOCUMENT_TREE}), copy the chosen folder into a
 * staging directory and let Python create the share from those files.</p>
 *
 * <p>Starting an activity from the background is restricted on modern Android
 * (the user is in Chrome, our app only has a foreground service).  We first try
 * to launch {@link FolderPickActivity} directly; if it has not acknowledged
 * within a moment we post a high-priority notification whose PendingIntent
 * launches the same activity (a notification tap is an allowed user action).
 * The page shows a waiting dialog explaining both possibilities.</p>
 */
public final class FolderPicker {
    private static final String TAG = "LanDropHost";
    static final String EXTRA_TOKEN = "com.landrop.host.FolderPicker.TOKEN";
    private static final String CHANNEL_ID = "landrop_folder_pick";
    private static final int NOTIFICATION_ID = 2;
    private static final int MAX_FILES = 5000;

    private static final Object LOCK = new Object();
    private static volatile Context appContext;
    private static String activeToken;
    private static boolean activityAcknowledged;

    private FolderPicker() {
    }

    static void init(Context context) {
        if (context != null) {
            appContext = context.getApplicationContext();
        }
    }

    /** Ask the UI to start the SAF folder picker.  Called from Python. */
    public static void requestPick(String token) {
        Context context = appContext;
        if (context == null) {
            throw new IllegalStateException("FolderPicker is not initialised");
        }
        if (token == null || token.isEmpty()) {
            throw new IllegalArgumentException("missing token");
        }
        synchronized (LOCK) {
            if (activeToken != null) {
                throw new IllegalStateException("a folder pick request is already active");
            }
            activeToken = token;
            activityAcknowledged = false;
        }

        Intent intent = new Intent(context, FolderPickActivity.class);
        intent.putExtra(EXTRA_TOKEN, token);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                | Intent.FLAG_ACTIVITY_NO_USER_ACTION
                | Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS);
        boolean launched = false;
        try {
            context.startActivity(intent);
            launched = true;
        } catch (Throwable error) {
            Log.w(TAG, "direct folder picker launch failed", error);
        }

        // Background activity starts are blocked on Android 10+ unless the app
        // is exempt.  If our translucent activity did not come up promptly,
        // leave a notification the user can tap (the tap is a valid user action).
        final boolean directLaunch = launched;
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            boolean stillWaiting;
            synchronized (LOCK) {
                stillWaiting = token.equals(activeToken) && !activityAcknowledged;
            }
            if (stillWaiting) {
                postPickNotification(context, token, directLaunch);
            }
        }, directLaunch ? 900 : 0);
    }

    /** Called from {@link FolderPickActivity#onCreate}. */
    static boolean markActivityCreated(String token) {
        synchronized (LOCK) {
            if (token == null || !token.equals(activeToken)) {
                return false;
            }
            activityAcknowledged = true;
        }
        cancelPickNotification();
        return true;
    }

    /** Called by the activity with the SAF tree URI, or null after cancel. */
    static void finishPick(String token, Uri uri) {
        synchronized (LOCK) {
            if (token == null || !token.equals(activeToken)) {
                return;
            }
            activeToken = null;
            activityAcknowledged = false;
        }
        cancelPickNotification();
        try {
            Python.getInstance().getModule("android_folder")
                    .callAttr("on_pick_result", token, uri == null ? "" : uri.toString());
        } catch (Throwable error) {
            Log.e(TAG, "could not deliver folder pick result", error);
        }
    }

    /** Python gave up waiting: make sure a late picker result is ignored. */
    public static void cancelPick(String token) {
        synchronized (LOCK) {
            if (token != null && token.equals(activeToken)) {
                activeToken = null;
                activityAcknowledged = false;
            }
        }
        cancelPickNotification();
    }

    private static void postPickNotification(Context context, String token, boolean directLaunchFailed) {
        try {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            if (manager == null) {
                return;
            }
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID, "选择文件夹", NotificationManager.IMPORTANCE_HIGH);
            channel.setDescription("在手机浏览器里分享文件夹时，用来打开系统文件夹选择器");
            channel.setShowBadge(false);
            manager.createNotificationChannel(channel);

            Intent intent = new Intent(context, FolderPickActivity.class);
            intent.putExtra(EXTRA_TOKEN, token);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                    | Intent.FLAG_ACTIVITY_NO_USER_ACTION
                    | Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS);
            PendingIntent pending = PendingIntent.getActivity(
                    context, token.hashCode(), intent,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

            String text = directLaunchFailed
                    ? "系统限制了后台弹窗 — 请点这里打开系统文件夹选择器"
                    : "请点这里打开系统文件夹选择器";
            Notification notification = new Notification.Builder(context, CHANNEL_ID)
                    .setSmallIcon(R.drawable.ic_stat_landrop)
                    .setContentTitle("选择要分享的文件夹")
                    .setContentText(text)
                    .setStyle(new Notification.BigTextStyle().bigText(
                            "点这里打开系统文件夹选择器；选中目标文件夹后点“使用此文件夹”，"
                                    + "局域快传会自动递归导入文件夹并创建分享。"))
                    .setAutoCancel(true)
                    .setOnlyAlertOnce(true)
                    .setCategory(Notification.CATEGORY_EVENT)
                    .setContentIntent(pending)
                    .build();
            manager.notify(NOTIFICATION_ID, notification);
        } catch (Throwable error) {
            Log.w(TAG, "could not post folder picker notification", error);
        }
    }

    private static void cancelPickNotification() {
        Context context = appContext;
        if (context == null) {
            return;
        }
        try {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.cancel(NOTIFICATION_ID);
            }
        } catch (Throwable ignored) {
        }
    }

    /**
     * Copy every file below the picked SAF tree into {@code stagingDirPath}.
     *
     * <p>Returns a JSON object: {@code {"ok":true,"folder":"name","files":[{"name",
     * "path","size","mime","tmp"}],"total":N}} or {@code {"ok":false,"error":"..."}}.
     * Sizes are the actual number of bytes copied, so callers never have to trust
     * the provider's SIZE column.</p>
     */
    public static String importTreeToStaging(String treeUriString, String stagingDirPath) {
        Context context = appContext;
        JSONObject result = new JSONObject();
        File staging = new File(stagingDirPath);
        try {
            if (context == null) {
                throw new IllegalStateException("FolderPicker is not initialised");
            }
            Uri tree = Uri.parse(treeUriString);
            if (tree == null || tree.getAuthority() == null) {
                throw new IllegalArgumentException("无效的文件夹地址");
            }
            String rootId = DocumentsContract.getTreeDocumentId(tree);
            String folderName = queryDisplayName(context, DocumentsContract.buildDocumentUriUsingTree(tree, rootId));
            if (folderName == null || folderName.trim().isEmpty()) {
                folderName = "分享文件夹";
            }
            if (!staging.isDirectory() && !staging.mkdirs()) {
                throw new IllegalStateException("无法创建导入暂存目录");
            }

            JSONArray files = new JSONArray();
            ArrayDeque<String[]> stack = new ArrayDeque<>();
            stack.push(new String[]{rootId, ""});
            Set<String> visited = new HashSet<>();
            visited.add(rootId);
            int counter = 0;
            long totalBytes = 0;

            while (!stack.isEmpty()) {
                String[] current = stack.pop();
                String parentId = current[0];
                String relDir = current[1];
                Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, parentId);
                String[] projection = {
                        DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                        DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                        DocumentsContract.Document.COLUMN_MIME_TYPE,
                };
                try (Cursor cursor = context.getContentResolver()
                        .query(children, projection, null, null, null)) {
                    if (cursor == null) {
                        throw new IllegalStateException("无法读取文件夹内容（提供方没有返回数据）");
                    }
                    while (cursor.moveToNext()) {
                        String docId = cursor.getString(0);
                        String name = cursor.getString(1);
                        String mime = cursor.getString(2);
                        if (docId == null || !visited.add(docId)) {
                            continue;
                        }
                        if (name == null || name.trim().isEmpty()) {
                            name = "未命名文件";
                        }
                        if (DocumentsContract.Document.MIME_TYPE_DIR.equals(mime)) {
                            stack.push(new String[]{
                                    docId, relDir.isEmpty() ? name : relDir + "/" + name});
                            continue;
                        }
                        counter += 1;
                        if (counter > MAX_FILES) {
                            throw new IllegalStateException(
                                    "文件夹内文件数量超过 " + MAX_FILES + " 个，请分批分享");
                        }
                        String tmp = "f" + counter + ".bin";
                        File dest = new File(staging, tmp);
                        long size = copyDocument(context, tree, docId, dest);
                        totalBytes += size;
                        JSONObject file = new JSONObject();
                        file.put("name", name);
                        file.put("path", relDir.isEmpty() ? name : relDir + "/" + name);
                        file.put("size", size);
                        file.put("mime", mime == null ? "application/octet-stream" : mime);
                        file.put("tmp", tmp);
                        files.put(file);
                    }
                }
            }
            if (counter == 0) {
                throw new IllegalStateException("这个文件夹里没有可分享的文件");
            }
            result.put("ok", true);
            result.put("folder", folderName);
            result.put("files", files);
            result.put("total", totalBytes);
            return result.toString();
        } catch (Throwable error) {
            Log.w(TAG, "folder import failed", error);
            deleteChildren(staging);
            try {
                result.put("ok", false);
                result.put("error", errorMessage(error));
            } catch (JSONException ignored) {
            }
            return result.toString();
        }
    }

    /** Drop the persistable SAF grant after the files have been copied. */
    public static void releaseTree(String treeUriString) {
        Context context = appContext;
        if (context == null || treeUriString == null || treeUriString.isEmpty()) {
            return;
        }
        try {
            context.getContentResolver().releasePersistableUriPermission(
                    Uri.parse(treeUriString), Intent.FLAG_GRANT_READ_URI_PERMISSION);
        } catch (Throwable ignored) {
        }
    }

    private static String queryDisplayName(Context context, Uri documentUri) {
        try (Cursor cursor = context.getContentResolver().query(
                documentUri,
                new String[]{DocumentsContract.Document.COLUMN_DISPLAY_NAME},
                null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                return cursor.getString(0);
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static long copyDocument(Context context, Uri tree, String docId, File dest) throws Exception {
        Uri documentUri = DocumentsContract.buildDocumentUriUsingTree(tree, docId);
        try (InputStream input = context.getContentResolver().openInputStream(documentUri);
             FileOutputStream output = new FileOutputStream(dest)) {
            if (input == null) {
                throw new IllegalStateException("无法读取文件内容");
            }
            byte[] buffer = new byte[256 * 1024];
            long total = 0;
            int read;
            while ((read = input.read(buffer)) != -1) {
                output.write(buffer, 0, read);
                total += read;
            }
            return total;
        }
    }

    private static void deleteChildren(File directory) {
        try {
            File[] children = directory.listFiles();
            if (children != null) {
                for (File child : children) {
                    if (child.isDirectory()) {
                        deleteChildren(child);
                    }
                    child.delete();
                }
            }
            directory.delete();
        } catch (Throwable ignored) {
        }
    }

    private static String errorMessage(Throwable error) {
        String message = error.getMessage();
        if (message == null || message.trim().isEmpty()) {
            message = error.getClass().getSimpleName();
        }
        return message;
    }
}
