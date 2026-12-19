package com.applicationtracker.workspace;

import android.app.Activity;
import android.content.res.AssetManager;
import android.content.res.Configuration;
import android.content.Intent;
import android.content.ActivityNotFoundException;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.util.AtomicFile;
import android.util.Base64;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.TextView;
import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONObject;

/** Experimental full-workspace host. It must not be presented as a release APK. */
public final class MainActivity extends Activity {
    private static final String ORIGIN = "https://appassets.androidplatform.net";
    private final ThreadPoolExecutor executor = new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, new ArrayBlockingQueue<>(64));
    private WebView view;
    private NativeApiBridge bridge;
    private PyObject entry;
    private AndroidGoogle google;
    private WorkspaceFilePicker filePicker;
    private volatile boolean destroyed;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        // Apply insets to the native container so web drawers and startup UI are safe too.
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        View content = findViewById(android.R.id.content);
        ViewCompat.setOnApplyWindowInsetsListener(content, (host, insets) -> {
            Insets safe = insets.getInsets(WindowInsetsCompat.Type.systemBars()
                | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            host.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        google = new AndroidGoogle(this);
        TextView status = new TextView(this);
        status.setPadding(32, 32, 32, 32);
        status.setText("Starting the local workspace…");
        setContentView(status);
        ViewCompat.requestApplyInsets(content);
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            status.setText("Update Android System WebView to use this workspace.");
            return;
        }
        executor.execute(() -> {
            try {
                File runtime = new File(getFilesDir(), "runtime");
                copyAssets(getAssets(), "runtime", runtime);
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                entry = Python.getInstance().getModule("android_entry");
                entry.callAttr("start", runtime.getAbsolutePath(), new File(getFilesDir(), "workspace").getAbsolutePath(), google, new AndroidSecrets(this));
                runOnUiThread(() -> { if (!destroyed) showWorkspace(); });
            } catch (Exception error) {
                // Never include workspace contents, provider credentials or Python tracebacks in UI/logs.
                runOnUiThread(() -> status.setText("The local workspace could not start."));
            }
        });
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (filePicker != null && filePicker.result(requestCode, resultCode, data)) return;
        if (google != null) google.onActivityResult(requestCode, resultCode, data);
    }

    private void showWorkspace() {
        WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/", new WebViewAssetLoader.AssetsPathHandler(this)).build();
        view = new WebView(this);
        view.getSettings().setJavaScriptEnabled(true);
        view.getSettings().setDomStorageEnabled(true);
        // Respect the frontend viewport so its mobile navigation matches the phone width.
        view.getSettings().setUseWideViewPort(true);
        view.getSettings().setAllowFileAccess(false);
        view.getSettings().setAllowContentAccess(true); // System-picked content URIs; file:// stays disabled.
        view.getSettings().setSupportMultipleWindows(false);
        filePicker = new WorkspaceFilePicker(this);
        view.setWebChromeClient(filePicker);
        bridge = new NativeApiBridge(executor, entry);
        WebViewCompat.addWebMessageListener(view, "trackerAndroid", Collections.singleton(ORIGIN), bridge);
        view.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView webView, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (!"https".equals(url.getScheme()) || !"appassets.androidplatform.net".equals(url.getHost()) || (url.getPort() != -1 && url.getPort() != 443)) return denied();
                String path = url.getEncodedPath();
                if (path != null && path.startsWith("/api/") && "GET".equals(request.getMethod())) return localGet(url);
                // Runtime/migration files are never part of the browser-facing asset surface.
                if (path == null || path.startsWith("/runtime/")) return denied();
                WebResourceResponse response = loader.shouldInterceptRequest(url);
                return response != null ? response : denied();
            }
            @Override public boolean shouldOverrideUrlLoading(WebView webView, WebResourceRequest request) {
                Uri url = request.getUrl();
                if ("https".equals(url.getScheme()) && "appassets.androidplatform.net".equals(url.getHost()) && (url.getPort() == -1 || url.getPort() == 443)) return false;
                // Open links explicitly tapped by the user in the system browser.
                boolean chatgptAuthorization = "auth.openai.com".equals(url.getHost())
                        && "/api/accounts/authorize".equals(url.getPath());
                if (request.isForMainFrame() && (request.hasGesture() || chatgptAuthorization) && "https".equals(url.getScheme())
                        && url.getHost() != null && url.getUserInfo() == null) {
                    try {
                        Intent browser = new Intent(Intent.ACTION_VIEW, url).addCategory(Intent.CATEGORY_BROWSABLE);
                        // Resolve the user's browser, rather than a provider app
                        // that claims its HTTPS sign-in links.
                        browser.setSelector(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_BROWSER));
                        startActivity(browser);
                    }
                    catch (ActivityNotFoundException ignored) { /* Leave the workspace open. */ }
                }
                return true;
            }
        });
        setContentView(view);
        ViewCompat.requestApplyInsets(findViewById(android.R.id.content));
        view.loadUrl(ORIGIN + "/index.html");
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        // Preserve the WebView, Python workspace and in-flight native bridge requests.
        if (view != null) view.invalidate();
        ViewCompat.requestApplyInsets(findViewById(android.R.id.content));
    }

    private WebResourceResponse localGet(Uri url) {
        try {
            String target = url.getEncodedPath() + (url.getEncodedQuery() == null ? "" : "?" + url.getEncodedQuery());
            JSONObject result = new JSONObject(entry.callAttr("request", "GET", target, "", "").toString());
            int status = result.getInt("status");
            if (status < 200 || status >= 300) return denied();
            byte[] body = Base64.decode(result.getString("body"), Base64.DEFAULT);
            if (body.length > 64 * 1024 * 1024) return denied();
            Map<String, String> headers = new HashMap<>();
            JSONArray pairs = result.getJSONArray("headers");
            for (int i = 0; i < pairs.length(); i++) { JSONArray pair = pairs.getJSONArray(i); headers.put(pair.getString(0), pair.getString(1)); }
            String contentType = headers.getOrDefault("content-type", "application/octet-stream").split(";")[0];
            return new WebResourceResponse(contentType, null, status, "OK", headers, new ByteArrayInputStream(body));
        } catch (Exception error) { return denied(); }
    }

    private static WebResourceResponse denied() {
        return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
    }

    private static void copyAssets(AssetManager assets, String path, File destination) throws IOException {
        String[] children = assets.list(path);
        if (children != null && children.length > 0) {
            if (!destination.isDirectory() && !destination.mkdirs()) throw new IOException("Cannot prepare application files");
            for (String child : children) copyAssets(assets, path + "/" + child, new File(destination, child));
            return;
        }
        File parent = destination.getParentFile();
        if (parent != null && !parent.isDirectory() && !parent.mkdirs()) throw new IOException("Cannot prepare application files");
        AtomicFile output = new AtomicFile(destination);
        FileOutputStream stream = output.startWrite();
        try (InputStream input = assets.open(path)) {
            byte[] buffer = new byte[16384]; int count;
            while ((count = input.read(buffer)) != -1) stream.write(buffer, 0, count);
            output.finishWrite(stream);
        } catch (IOException error) { output.failWrite(stream); throw error; }
    }

    @Override protected void onDestroy() {
        destroyed = true;
        if (google != null) google.close();
        if (filePicker != null) filePicker.close();
        if (bridge != null) bridge.close();
        if (view != null) view.destroy();
        executor.execute(() -> { if (entry != null) entry.callAttr("stop"); });
        executor.shutdown();
        super.onDestroy();
    }
}
