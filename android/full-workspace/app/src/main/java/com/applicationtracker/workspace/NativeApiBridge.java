package com.applicationtracker.workspace;

import android.net.Uri;
import android.webkit.WebView;
import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebMessageCompat;
import androidx.webkit.WebViewCompat;
import com.chaquo.python.PyObject;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Main-frame-only, in-process workspace requests; no local TCP listener. */
final class NativeApiBridge implements WebViewCompat.WebMessageListener {
    private static final String ORIGIN = "https://appassets.androidplatform.net";
    private static final int CHUNK = 64 * 1024;
    private static final int MAX_REQUEST_CHARS = 32 * 1024 * 1024;
    private static final int MAX_RESPONSE_CHARS = 1400 * CHUNK;
    private static final int MAX_PENDING = 64;
    private final Map<String, Pending> pending = new HashMap<>();
    private final ExecutorService executor;
    private final PyObject entry;
    private int bufferedChars;
    private boolean closed;

    private static final class Pending {
        String method, target, contentType;
        int parts, next;
        boolean submitted, cancelled;
        final StringBuilder body = new StringBuilder();
    }

    NativeApiBridge(ExecutorService executor, PyObject entry) {
        this.executor = executor;
        this.entry = entry;
    }

    @Override public void onPostMessage(WebView view, WebMessageCompat message, Uri origin,
                                        boolean mainFrame, JavaScriptReplyProxy reply) {
        if (!mainFrame || !ORIGIN.equals(origin.toString()) || message.getData() == null || message.getData().length() > CHUNK + 4096) return;
        String id = null;
        try {
            JSONObject data = new JSONObject(message.getData());
            id = data.getString("id");
            if (!id.matches("[0-9a-fA-F-]{36}")) return;
            String type = data.getString("type");
            synchronized (pending) {
                if (closed) return;
                if ("start".equals(type)) {
                    int parts = data.getInt("parts");
                    String target = data.getString("target"), method = data.getString("method"), contentType = data.getString("contentType");
                    if (pending.size() >= MAX_PENDING || pending.containsKey(id) || parts < 0 || parts > 512 ||
                            target.length() > 8192 || method.length() > 12 || contentType.length() > 512) throw new IllegalArgumentException();
                    Pending request = new Pending();
                    request.parts = parts; request.target = target; request.method = method; request.contentType = contentType;
                    pending.put(id, request);
                } else if ("cancel".equals(type)) {
                    Pending request = pending.get(id);
                    if (request != null && request.submitted) request.cancelled = true;
                    else discard(id);
                } else {
                    Pending request = pending.get(id);
                    if (request == null || request.submitted) return;
                    if ("chunk".equals(type)) {
                        String chunk = data.getString("data");
                        if (data.getInt("index") != request.next || request.next >= request.parts || chunk.length() > CHUNK ||
                                request.body.length() + chunk.length() > MAX_REQUEST_CHARS || bufferedChars + chunk.length() > MAX_REQUEST_CHARS * 2) throw new IllegalArgumentException();
                        request.body.append(chunk); request.next++; bufferedChars += chunk.length();
                    } else if ("end".equals(type)) {
                        if (request.next != request.parts) throw new IllegalArgumentException();
                        request.submitted = true;
                        final String requestId = id;
                        executor.execute(() -> execute(view, reply, requestId, request));
                    } else throw new IllegalArgumentException();
                }
            }
        } catch (JSONException | IllegalArgumentException | RejectedExecutionException error) {
            if (id != null) {
                synchronized (pending) { discard(id); }
                sendError(reply, id);
            }
        }
    }

    private void execute(WebView view, JavaScriptReplyProxy reply, String id, Pending request) {
        synchronized (pending) {
            if (closed || pending.get(id) != request) return;
            if (request.cancelled) { discard(id); return; }
        }
        try {
            JSONObject result = new JSONObject(entry.callAttr("request", request.method, request.target,
                    request.body.toString(), request.contentType).toString());
            String body = result.getString("body");
            if (body.length() > MAX_RESPONSE_CHARS) throw new IllegalArgumentException();
            JSONArray headers = result.getJSONArray("headers");
            int status = result.getInt("status"), parts = (body.length() + CHUNK - 1) / CHUNK;
            view.post(() -> {
                synchronized (pending) { if (closed || pending.get(id) != request) return; if (request.cancelled) { discard(id); return; } discard(id); }
                try {
                    reply.postMessage(new JSONObject().put("type", "response").put("id", id).put("status", status).put("headers", headers).put("parts", parts).toString());
                    for (int index = 0; index < parts; index++) {
                        reply.postMessage(new JSONObject().put("type", "chunk").put("id", id).put("index", index)
                                .put("data", body.substring(index * CHUNK, Math.min(body.length(), (index + 1) * CHUNK))).toString());
                    }
                    reply.postMessage(new JSONObject().put("type", "end").put("id", id).toString());
                } catch (JSONException ignored) { sendError(reply, id); }
            });
        } catch (Exception error) {
            view.post(() -> {
                synchronized (pending) { if (closed || pending.get(id) != request) return; if (request.cancelled) { discard(id); return; } discard(id); }
                sendError(reply, id);
            });
        }
    }

    private void discard(String id) {
        Pending request = pending.remove(id);
        if (request != null) { request.cancelled = true; bufferedChars -= request.body.length(); }
    }

    private static void sendError(JavaScriptReplyProxy reply, String id) {
        try { reply.postMessage(new JSONObject().put("type", "error").put("id", id).toString()); }
        catch (JSONException ignored) { /* No user data is logged. */ }
    }

    void close() {
        synchronized (pending) { closed = true; for (Pending request : pending.values()) request.cancelled = true; pending.clear(); bufferedChars = 0; }
    }
}
