package com.applicationtracker.phone;

import android.app.Activity;
import android.content.res.Configuration;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import java.io.ByteArrayInputStream;

public final class MainActivity extends Activity {
    private WebView view;
    private PhoneUpdates updates;
    private PhoneServices services;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        // Keep the entire WebView (including fixed web menus) inside system UI.
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        View content = findViewById(android.R.id.content);
        ViewCompat.setOnApplyWindowInsetsListener(content, (host, insets) -> {
            Insets safe = insets.getInsets(WindowInsetsCompat.Type.systemBars()
                | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            host.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
            .addPathHandler("/", new WebViewAssetLoader.AssetsPathHandler(this)).build();
        view = new WebView(this);
        view.getSettings().setJavaScriptEnabled(true);
        view.getSettings().setDomStorageEnabled(true);
        view.getSettings().setUseWideViewPort(true);
        view.getSettings().setAllowFileAccess(false);
        view.getSettings().setAllowContentAccess(true); // Only system-picked content URIs; file:// stays disabled.
        view.getSettings().setUserAgentString(view.getSettings().getUserAgentString() + " ApplicationTrackerAndroid/1");
        view.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView webView, WebResourceRequest request) {
                WebResourceResponse response = loader.shouldInterceptRequest(request.getUrl());
                if (response != null && request.getUrl().getPath() != null && request.getUrl().getPath().endsWith(".mjs")) response.setMimeType("text/javascript");
                String host = request.getUrl().getHost();
                if (response == null && "https".equals(request.getUrl().getScheme()) &&
                    ("www.googleapis.com".equals(host) || "openidconnect.googleapis.com".equals(host))) return null;
                // Never fall back to the network for missing bundled files.
                return response != null ? response : new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", java.util.Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
            }
            @Override public boolean shouldOverrideUrlLoading(WebView webView, WebResourceRequest request) { return true; }
        });
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            services = new PhoneServices(this); view.setWebChromeClient(services);
            WebViewCompat.addWebMessageListener(view, "trackerPhoneNative", java.util.Collections.singleton("https://appassets.androidplatform.net"), services);
            updates = new PhoneUpdates(this);
            WebViewCompat.addWebMessageListener(view, "trackerPhoneUpdates", java.util.Collections.singleton("https://appassets.androidplatform.net"), updates);
            updates.start();
        }
        setContentView(view);
        ViewCompat.requestApplyInsets(content);
        view.loadUrl("https://appassets.androidplatform.net/phone/index.html");
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        // Resize the existing document; do not recreate its unlocked state or draft.
        if (view != null) view.invalidate();
        ViewCompat.requestApplyInsets(findViewById(android.R.id.content));
    }

    @Override protected void onResume() { super.onResume(); if (updates != null) updates.resume(); }
    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (services != null && services.result(requestCode, resultCode, data)) return;
        super.onActivityResult(requestCode, resultCode, data);
    }
    @Override protected void onDestroy() { if (services != null) services.close(); if (updates != null) updates.close(); if (view != null) view.destroy(); super.onDestroy(); }
}
