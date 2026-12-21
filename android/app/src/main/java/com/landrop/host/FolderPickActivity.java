package com.landrop.host;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;

/**
 * Invisible trampoline that opens the system Storage Access Framework folder
 * picker on behalf of the web page running in the phone's browser.
 *
 * <p>It is started either directly by {@link FolderPicker} (when background
 * activity starts are allowed) or from the folder-pick notification's
 * PendingIntent.  The result is handed back to Python via
 * {@link FolderPicker#finishPick(String, Uri)}; this activity never shows UI
 * of its own.</p>
 */
public class FolderPickActivity extends Activity {
    private static final int REQUEST_PICK_DIRECTORY = 9001;
    private static final String STATE_TOKEN = "token";

    private String token;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        token = savedInstanceState != null
                ? savedInstanceState.getString(STATE_TOKEN)
                : getIntent().getStringExtra(FolderPicker.EXTRA_TOKEN);
        if (token == null || !FolderPicker.markActivityCreated(token)) {
            finish();
            return;
        }
        if (savedInstanceState == null) {
            openDirectoryPicker();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putString(STATE_TOKEN, token);
    }

    private void openDirectoryPicker() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION
                | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                | Intent.FLAG_GRANT_PREFIX_URI_PERMISSION);
        try {
            startActivityForResult(intent, REQUEST_PICK_DIRECTORY);
        } catch (ActivityNotFoundException error) {
            FolderPicker.finishPick(token, null);
            finish();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_PICK_DIRECTORY) {
            return;
        }
        Uri uri = (resultCode == RESULT_OK && data != null) ? data.getData() : null;
        if (uri != null) {
            // We copy the files right away; the persistable grant just keeps them
            // readable until Python is done with the import.
            try {
                getContentResolver().takePersistableUriPermission(
                        uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Throwable ignored) {
            }
        }
        FolderPicker.finishPick(token, uri);
        finish();
    }

    @Override
    protected void onDestroy() {
        if (isFinishing()) {
            // Covers leaving the trampoline without a picker result (e.g. the
            // user pressed back before the picker opened).  A second call for an
            // already-delivered result is ignored by FolderPicker.
            FolderPicker.finishPick(token, null);
        }
        super.onDestroy();
    }
}
