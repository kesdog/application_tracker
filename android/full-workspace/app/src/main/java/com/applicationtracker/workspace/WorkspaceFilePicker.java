package com.applicationtracker.workspace;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Set;

/** Grant the WebView access only to a document explicitly selected by the user. */
final class WorkspaceFilePicker extends WebChromeClient {
    private final Activity activity;
    private ValueCallback<Uri[]> pending;
    // Google authorization uses request codes 4107–30000.
    private int nextCode = 31001, activeCode = -1;

    WorkspaceFilePicker(Activity activity) { this.activity = activity; }

    @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
        Uri page = Uri.parse(view.getUrl() == null ? "" : view.getUrl());
        if (!"https".equals(page.getScheme()) || !"appassets.androidplatform.net".equals(page.getHost())
                || (page.getPort() != -1 && page.getPort() != 443) || params.getMode() != FileChooserParams.MODE_OPEN) return false;
        close();
        pending = callback;
        activeCode = nextCode++;
        if (nextCode > 65000) nextCode = 31001;
        Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType("*/*").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        String[] types = mimeTypes(params.getAcceptTypes());
        if (types.length > 0) pick.putExtra(Intent.EXTRA_MIME_TYPES, types);
        try { activity.startActivityForResult(pick, activeCode); }
        catch (ActivityNotFoundException | SecurityException ignored) { close(); }
        return true;
    }

    boolean result(int code, int resultCode, Intent data) {
        if (code != activeCode) return false;
        ValueCallback<Uri[]> callback = pending;
        pending = null; activeCode = -1;
        Uri uri = resultCode == Activity.RESULT_OK && data != null ? data.getData() : null;
        if (callback != null) callback.onReceiveValue(uri != null && "content".equals(uri.getScheme()) ? new Uri[]{uri} : null);
        return true;
    }

    void close() {
        ValueCallback<Uri[]> callback = pending;
        pending = null; activeCode = -1;
        if (callback != null) callback.onReceiveValue(null);
    }

    static String[] mimeTypes(String[] accept) {
        Set<String> result = new LinkedHashSet<>();
        if (accept == null) return new String[0];
        for (String group : accept) {
            if (group == null) continue;
            for (String item : group.split(",")) {
                String type = item.trim().toLowerCase(Locale.ROOT);
                switch (type) {
                    case ".pdf": type = "application/pdf"; break;
                    case ".docx": type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"; break;
                    case ".txt": type = "text/plain"; break;
                    case ".md":
                        result.add("text/plain"); result.add("text/x-markdown");
                        result.add("application/octet-stream"); type = "text/markdown"; break;
                    case ".zip": type = "application/zip"; break;
                    case ".json": type = "application/json"; break;
                    default: break;
                }
                if ("*/*".equals(type)) return new String[0];
                if (type.matches("[a-z0-9!#$&^_.+-]+/(?:[a-z0-9!#$&^_.+-]+|\\*)")) result.add(type);
            }
        }
        return result.toArray(new String[0]);
    }
}
