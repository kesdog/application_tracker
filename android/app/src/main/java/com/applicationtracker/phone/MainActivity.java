package com.applicationtracker.phone;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import java.io.ByteArrayInputStream;

public final class MainActivity extends Activity {
    private WebView view;
    private PhoneUpdates updates;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
            .addPathHandler("/", new WebViewAssetLoader.AssetsPathHandler(this)).build();
        view = new WebView(this);
        view.getSettings().setJavaScriptEnabled(true);
        view.getSettings().setDomStorageEnabled(true);
        view.getSettings().setAllowFileAccess(false);
        view.getSettings().setAllowContentAccess(false);
        view.getSettings().setUserAgentString(view.getSettings().getUserAgentString() + " ApplicationTrackerAndroid/1");
        view.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView webView, WebResourceRequest request) {
                WebResourceResponse response = loader.shouldInterceptRequest(request.getUrl());
                // Never fall back to the network for missing bundled files.
                return response != null ? response : new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", java.util.Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
            }
            @Override public boolean shouldOverrideUrlLoading(WebView webView, WebResourceRequest request) { return true; }
        });
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            updates = new PhoneUpdates(this);
            WebViewCompat.addWebMessageListener(view, "trackerPhoneUpdates", java.util.Collections.singleton("https://appassets.androidplatform.net"), updates);
            updates.start();
        }
        setContentView(view);
        view.loadUrl("https://appassets.androidplatform.net/phone/index.html");
    }

    @Override protected void onResume() { super.onResume(); if (updates != null) updates.resume(); }
    @Override protected void onDestroy() { if (updates != null) updates.close(); if (view != null) view.destroy(); super.onDestroy(); }
}
