package com.applicationtracker.phone;

import android.app.Activity;
import android.accounts.Account;
import android.content.Intent;
import android.net.Uri;
import android.util.Base64;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebMessageCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import com.google.android.gms.auth.api.identity.AuthorizationRequest;
import com.google.android.gms.auth.api.identity.AuthorizationResult;
import com.google.android.gms.auth.api.identity.ClearTokenRequest;
import com.google.android.gms.auth.api.identity.Identity;
import com.google.android.gms.common.api.Scope;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONObject;

/** APK-only consent, picked files and fixed-host AI HTTPS. No credentials are persisted. */
final class PhoneServices extends WebChromeClient implements WebViewCompat.WebMessageListener {
    private static final int GOOGLE = 5201, OPEN = 5202, SAVE = 5203;
    private final Activity activity;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private JavaScriptReplyProxy googleReply, saveReply;
    private String googleId, saveId;
    private byte[] saveBytes;
    private ValueCallback<Uri[]> chooser;
    private boolean closed, networkBusy;
    PhoneServices(Activity activity) { this.activity = activity; }
    private void reply(JavaScriptReplyProxy proxy, String id, Object result, String error) {
        activity.runOnUiThread(() -> {
            if (closed) return;
            try { JSONObject value = new JSONObject().put("id", id);
                if (error != null) value.put("error", error); else value.put("result", result);
                if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) proxy.postMessage(value.toString());
            } catch (Exception ignored) { /* Destroyed WebView; never log tokens or provider responses. */ }
        });
    }
    @Override public void onPostMessage(WebView view, WebMessageCompat message, Uri origin, boolean main, JavaScriptReplyProxy proxy) {
        if (closed || !main || !"https://appassets.androidplatform.net".equals(origin.toString())) return;
        String id = "";
        try {
            String text = message.getData();
            if (text == null || text.length() > 3 * 1024 * 1024) throw new IllegalArgumentException();
            JSONObject data = new JSONObject(text); id = data.getString("id");
            if (!id.matches("[a-f0-9-]{36}")) throw new IllegalArgumentException();
            String operation = data.getString("operation");
            if (operation.equals("google")) { authorize(proxy, id, data.optString("login_hint", ""), data.optBoolean("select_account", true)); return; }
            if (operation.equals("google-clear")) {
                String token = data.getString("token"); if (token.length() > 4000) throw new IllegalArgumentException();
                final String requestId = id;
                Identity.getAuthorizationClient(activity).clearToken(ClearTokenRequest.builder().setToken(token).build())
                    .addOnCompleteListener(result -> reply(proxy, requestId, result.isSuccessful(), null)); return;
            }
            if (operation.equals("save-file")) {
                if (saveReply != null) throw new IllegalArgumentException();
                byte[] bytes = Base64.decode(data.getString("content_base64"), Base64.DEFAULT);
                if (!PhoneServicePolicy.safeFile(data.getString("filename"), data.getString("mime"), bytes.length)) throw new IllegalArgumentException();
                saveReply = proxy; saveId = id; saveBytes = bytes;
                Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(data.getString("mime")).putExtra(Intent.EXTRA_TITLE, data.getString("filename"));
                activity.startActivityForResult(intent, SAVE); return;
            }
            if (operation.equals("ai")) {
                if (networkBusy) throw new IllegalArgumentException();
                String endpoint = PhoneServicePolicy.endpoint(data.getString("provider"), data.getString("action"));
                String key = data.getString("api_key");
                if (key.isEmpty() || key.length() > 4000 || key.contains("\n") || key.contains("\r")) throw new IllegalArgumentException();
                networkBusy = true; final String requestId = id;
                executor.execute(() -> {
                    HttpURLConnection connection = null;
                    try {
                        connection = (HttpURLConnection) new URL(endpoint).openConnection();
                        connection.setInstanceFollowRedirects(false); connection.setConnectTimeout(15000); connection.setReadTimeout(90000);
                        connection.setRequestProperty("Content-Type", "application/json");
                        if (data.getString("provider").equals("chatgpt")) connection.setRequestProperty("Authorization", "Bearer " + key);
                        else { connection.setRequestProperty("x-api-key", key); connection.setRequestProperty("anthropic-version", "2023-06-01"); }
                        if (data.getString("action").equals("generate")) {
                            connection.setRequestMethod("POST"); connection.setDoOutput(true);
                            byte[] body = data.getJSONObject("body").toString().getBytes(StandardCharsets.UTF_8);
                            if (body.length > 1536 * 1024) throw new IllegalArgumentException();
                            try (OutputStream stream = connection.getOutputStream()) { stream.write(body); }
                        }
                        int status = connection.getResponseCode();
                        if (status != 200) { reply(proxy, requestId, null, status == 401 || status == 403 ? "Check the provider API key on this phone." : status == 429 ? "The AI provider reached a usage limit. Try again later." : "The AI provider is unavailable. Try again."); return; }
                        try (InputStream stream = connection.getInputStream()) {
                            ByteArrayOutputStream output = new ByteArrayOutputStream(); byte[] buffer = new byte[8192]; int count;
                            while ((count = stream.read(buffer)) != -1) { if (output.size() + count > 2 * 1024 * 1024) throw new IllegalArgumentException(); output.write(buffer, 0, count); }
                            reply(proxy, requestId, new JSONObject(output.toString("UTF-8")), null);
                        }
                    } catch (Exception ignored) { reply(proxy, requestId, null, "The AI request failed. Your saved letters are preserved."); }
                    finally { if (connection != null) connection.disconnect(); activity.runOnUiThread(() -> networkBusy = false); }
                }); return;
            }
            throw new IllegalArgumentException();
        } catch (Exception ignored) { reply(proxy, id, null, "This action could not be completed. Try again."); }
    }
    private void authorize(JavaScriptReplyProxy proxy, String id, String hint, boolean selectAccount) {
        if (googleReply != null) { reply(proxy, id, null, "Google authorization is already in progress."); return; }
        googleReply = proxy; googleId = id;
        AuthorizationRequest.Builder builder = AuthorizationRequest.builder().setRequestedScopes(Arrays.asList(
            new Scope("https://www.googleapis.com/auth/drive.appdata"), new Scope("openid"),
            new Scope("https://www.googleapis.com/auth/userinfo.email")));
        if (!hint.isEmpty() && hint.length() <= 320) builder.setAccount(new Account(hint, "com.google"));
        else if (selectAccount) builder.setPrompt(AuthorizationRequest.Prompt.SELECT_ACCOUNT);
        Identity.getAuthorizationClient(activity).authorize(builder.build()).addOnSuccessListener(result -> {
            if (closed || googleReply == null) return;
            if (!result.hasResolution()) { googleResult(result); return; }
            try { activity.startIntentSenderForResult(result.getPendingIntent().getIntentSender(), GOOGLE, null, 0, 0, 0); }
            catch (Exception ignored) { googleError(); }
        }).addOnFailureListener(error -> googleError());
    }
    private void googleResult(AuthorizationResult result) {
        if (googleReply == null) return;
        try { JSONObject token = new JSONObject().put("access_token", result.getAccessToken()).put("expires_in", 3600)
                .put("scope", android.text.TextUtils.join(" ", result.getGrantedScopes()));
            reply(googleReply, googleId, token, null);
        } catch (Exception ignored) { googleError(); }
        googleReply = null; googleId = null;
    }
    private void googleError() { if (googleReply != null) reply(googleReply, googleId, null, "Google authorization was cancelled or is not configured for this APK."); googleReply = null; googleId = null; }
    @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
        if (chooser != null) chooser.onReceiveValue(null);
        chooser = callback;
        try { activity.startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*").putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/pdf", "text/plain"}), OPEN); }
        catch (Exception ignored) { chooser.onReceiveValue(null); chooser = null; }
        return true;
    }
    boolean result(int code, int resultCode, Intent data) {
        if (code == GOOGLE) {
            try { if (resultCode != Activity.RESULT_OK || data == null) { googleError(); return true; }
                googleResult(Identity.getAuthorizationClient(activity).getAuthorizationResultFromIntent(data));
            } catch (Exception ignored) { googleError(); } return true;
        }
        if (code == OPEN) {
            if (chooser != null) { Uri uri = resultCode == Activity.RESULT_OK && data != null ? data.getData() : null;
                chooser.onReceiveValue(uri != null && "content".equals(uri.getScheme()) ? new Uri[]{uri} : null); chooser = null; }
            return true;
        }
        if (code == SAVE) {
            JavaScriptReplyProxy proxy = saveReply; String id = saveId; byte[] bytes = saveBytes;
            saveReply = null; saveId = null; saveBytes = null;
            if (proxy == null) return true;
            Uri uri = resultCode == Activity.RESULT_OK && data != null ? data.getData() : null;
            if (uri == null || !"content".equals(uri.getScheme())) { reply(proxy, id, null, "File export was cancelled."); return true; }
            executor.execute(() -> {
                try (OutputStream stream = activity.getContentResolver().openOutputStream(uri, "wt")) {
                    if (stream == null) throw new IllegalArgumentException(); stream.write(bytes); reply(proxy, id, true, null);
                } catch (Exception ignored) { reply(proxy, id, null, "The letter file could not be saved."); }
                finally { if (bytes != null) Arrays.fill(bytes, (byte) 0); }
            }); return true;
        }
        return false;
    }
    void close() { closed = true; if (chooser != null) chooser.onReceiveValue(null); chooser = null; googleReply = null; saveReply = null; if (saveBytes != null) Arrays.fill(saveBytes, (byte) 0); saveBytes = null; executor.shutdownNow(); }
}
