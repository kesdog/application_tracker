package com.applicationtracker.phone;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.webkit.WebView;
import androidx.core.content.FileProvider;
import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebMessageCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONObject;

/** Startup checks are read-only. Only an explicit Update command starts installation. */
final class PhoneUpdates implements WebViewCompat.WebMessageListener {
    private final Activity activity;
    private final SharedPreferences preferences;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private UpdateFeed offer;
    private JavaScriptReplyProxy reply;
    private boolean busy, waitingPermission, closed;
    private String error = "";
    PhoneUpdates(Activity activity) {
        this.activity = activity;
        preferences = activity.getSharedPreferences("application-updates", 0);
    }
    void start() {
        // Preview APKs have a separate package ID and never consume production updates.
        if (BuildConfig.DEBUG) return;
        executor.execute(() -> {
            try {
                HttpURLConnection connection = connect("https://github.com/kesdog/application_tracker/releases/latest/download/updates-android-universal.json");
                String raw;
                try (InputStream input = connection.getInputStream()) {
                    ByteArrayOutputStream result = new ByteArrayOutputStream(); byte[] buffer = new byte[8192]; int count;
                    while ((count = input.read(buffer)) != -1) { if (result.size() + count > 65536) throw new SecurityException(); result.write(buffer, 0, count); }
                    raw = result.toString("UTF-8");
                } finally { connection.disconnect(); }
                UpdateFeed next = UpdateFeed.verify(raw, BuildConfig.UPDATE_PUBLIC_KEY, activity.getPackageName(), BuildConfig.VERSION_CODE);
                activity.runOnUiThread(() -> { if (!closed && next != null && !preferences.getString("skip", "").equals(next.version)) { offer = next; publish(); } });
            } catch (Exception ignored) { /* Offline/unpublished/invalid updates never block local tracking. */ }
        });
    }
    @Override public void onPostMessage(WebView view, WebMessageCompat message, Uri origin, boolean mainFrame, JavaScriptReplyProxy sender) {
        if (!mainFrame || !"https".equals(origin.getScheme()) || !"appassets.androidplatform.net".equals(origin.getHost()) || (origin.getPort() != -1 && origin.getPort() != 443) || closed) return;
        reply = sender;
        try {
            JSONObject action = new JSONObject(message.getData());
            String command = action.getString("action");
            if (command.equals("status")) { publish(); return; }
            if (offer == null || busy || !offer.version.equals(action.optString("version"))) return;
            if (command.equals("later")) { offer = null; publish(); }
            else if (command.equals("skip")) { preferences.edit().putString("skip", offer.version).apply(); offer = null; publish(); }
            else if (command.equals("install")) install();
        } catch (Exception ignored) { /* Ignore malformed/untrusted bridge commands. */ }
    }
    private void publish() {
        if (reply == null || closed || !WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) return;
        try {
            JSONObject state = new JSONObject().put("version", offer == null ? JSONObject.NULL : offer.version).put("busy", busy).put("error", error);
            reply.postMessage(state.toString());
        } catch (Exception ignored) { /* WebView may have been destroyed during an activity transition. */ }
    }
    void resume() { if (waitingPermission && activity.getPackageManager().canRequestPackageInstalls()) { waitingPermission = false; install(); } }
    private void install() {
        if (offer == null || busy) return;
        if (!activity.getPackageManager().canRequestPackageInstalls()) {
            waitingPermission = true;
            // Return from the mandatory system permission screen continues the same app action.
            activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + activity.getPackageName())));
            return;
        }
        final UpdateFeed selected = offer;
        busy = true; error = ""; publish();
        executor.execute(() -> {
            try {
                File directory = new File(activity.getCacheDir(), "updates");
                if (!directory.isDirectory() && !directory.mkdirs()) throw new IllegalStateException();
                File apk = new File(directory, "phone-update.apk");
                MessageDigest hash = MessageDigest.getInstance("SHA-256"); long total = 0;
                HttpURLConnection connection = connect(selected.url);
                try (InputStream input = connection.getInputStream(); FileOutputStream output = new FileOutputStream(apk)) {
                    byte[] buffer = new byte[65536]; int count;
                    while ((count = input.read(buffer)) != -1) { total += count; if (total > selected.size) throw new SecurityException(); hash.update(buffer, 0, count); output.write(buffer, 0, count); }
                } finally { connection.disconnect(); }
                if (total != selected.size || !hex(hash.digest()).equals(selected.sha256)) throw new SecurityException();
                int flags = Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
                PackageInfo installed = activity.getPackageManager().getPackageInfo(activity.getPackageName(), flags);
                PackageInfo candidate = activity.getPackageManager().getPackageArchiveInfo(apk.getAbsolutePath(), flags);
                if (candidate == null || !candidate.packageName.equals(installed.packageName) || candidate.versionCode != selected.versionCode) throw new SecurityException();
                Signature[] currentSigners = Build.VERSION.SDK_INT >= 28 ? installed.signingInfo.getApkContentsSigners() : installed.signatures;
                Signature[] newSigners = Build.VERSION.SDK_INT >= 28 ? candidate.signingInfo.getApkContentsSigners() : candidate.signatures;
                if (currentSigners.length != 1 || newSigners.length != 1 || !currentSigners[0].equals(newSigners[0])) throw new SecurityException();
                activity.runOnUiThread(() -> {
                    if (closed) return;
                    Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".updates", apk);
                    activity.startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
                    busy = false; publish();
                });
            } catch (Exception failure) { activity.runOnUiThread(() -> { busy = false; error = "The update could not be installed. Your data was preserved."; publish(); }); }
        });
    }
    private static String hex(byte[] value) { StringBuilder result = new StringBuilder(); for (byte b : value) result.append(String.format("%02x", b & 255)); return result.toString(); }
    private static HttpURLConnection connect(String address) throws Exception {
        URL url = new URL(address);
        for (int attempt = 0; attempt < 6; attempt++) {
            String host = url.getHost();
            if (!url.getProtocol().equals("https") || url.getUserInfo() != null || (url.getPort() != -1 && url.getPort() != 443) ||
                !(host.equals("github.com") || host.equals("release-assets.githubusercontent.com") || host.equals("objects.githubusercontent.com"))) throw new SecurityException();
            HttpURLConnection connection = (HttpURLConnection) url.openConnection();
            connection.setInstanceFollowRedirects(false); connection.setConnectTimeout(15000); connection.setReadTimeout(30000);
            int status = connection.getResponseCode();
            if (status == 200) return connection;
            String location = connection.getHeaderField("Location"); connection.disconnect();
            if (status < 300 || status > 399 || location == null) throw new IllegalStateException();
            url = new URL(url, location);
        }
        throw new SecurityException();
    }
    void close() { closed = true; reply = null; executor.shutdownNow(); }
}
