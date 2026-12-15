package com.applicationtracker.workspace;

import android.app.Activity;
import android.content.Intent;
import com.google.android.gms.auth.api.identity.AuthorizationRequest;
import com.google.android.gms.auth.api.identity.AuthorizationResult;
import com.google.android.gms.auth.api.identity.ClearTokenRequest;
import com.google.android.gms.auth.api.identity.Identity;
import com.google.android.gms.common.api.Scope;
import com.google.android.gms.common.api.ApiException;
import com.google.android.gms.tasks.Tasks;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Native Google consent; tokens are returned only to the in-process Python host. */
public final class AndroidGoogle {
    private int nextRequestCode = 4107, activeRequestCode;
    private final Activity activity;
    private CountDownLatch waiting;
    private String token;
    private boolean failed;
    private int lastErrorCode = -1;
    public AndroidGoogle(Activity activity) { this.activity = activity; }

    public String authorize(boolean interactive) throws Exception {
        CountDownLatch current = new CountDownLatch(1);
        final int requestCode;
        synchronized (this) {
            if (waiting != null) throw new IllegalStateException("Google authorization already in progress");
            waiting = current; token = null; failed = false; lastErrorCode = -1;
            requestCode = nextRequestCode++;
            if (nextRequestCode > 30000) nextRequestCode = 4107;
            activeRequestCode = requestCode;
        }
        activity.runOnUiThread(() -> {
          try {
            AuthorizationRequest request = AuthorizationRequest.builder().setRequestedScopes(Arrays.asList(
                    new Scope("https://www.googleapis.com/auth/drive.appdata"),
                    new Scope("openid"), new Scope("https://www.googleapis.com/auth/userinfo.email"))).build();
            Identity.getAuthorizationClient(activity).authorize(request)
                    .addOnSuccessListener(result -> {
                        if (!isCurrent(current)) return;
                        if (!result.hasResolution()) { finish(current, result.getAccessToken()); return; }
                        if (!interactive || result.getPendingIntent() == null) { finish(current, null); return; }
                        try { activity.startIntentSenderForResult(result.getPendingIntent().getIntentSender(), requestCode, null, 0, 0, 0); }
                        catch (Exception error) { finish(current, null); }
                    }).addOnFailureListener(error -> fail(current, error));
          } catch (RuntimeException error) { finish(current, null); }
        });
        boolean completed;
        try { completed = current.await(interactive ? 150 : 15, TimeUnit.SECONDS); }
        catch (InterruptedException error) {
            synchronized (this) { if (waiting == current) waiting = null; token = null; }
            Thread.currentThread().interrupt();
            throw error;
        }
        synchronized (this) {
            String result = token;
            boolean bad = failed || !completed || result == null || result.isEmpty();
            if (waiting == current) waiting = null;
            token = null;
            if (bad) throw new IllegalStateException("Google authorization was not completed");
            return result;
        }
    }
    public boolean onActivityResult(int requestCode, int resultCode, Intent data) {
        CountDownLatch current;
        synchronized (this) { if (requestCode != activeRequestCode) return false; current = waiting; }
        if (current == null) return true;
        if (resultCode != Activity.RESULT_OK || data == null) { finish(current, null); return true; }
        try {
            AuthorizationResult result = Identity.getAuthorizationClient(activity).getAuthorizationResultFromIntent(data);
            finish(current, result.getAccessToken());
        } catch (Exception error) { fail(current, error); }
        return true;
    }
    private synchronized boolean isCurrent(CountDownLatch current) { return waiting == current && current.getCount() != 0; }
    public synchronized int getLastErrorCode() { return lastErrorCode; }
    private synchronized void fail(CountDownLatch current, Exception error) {
        if (!isCurrent(current)) return;
        if (error instanceof ApiException) lastErrorCode = ((ApiException) error).getStatusCode();
        finish(current, null);
    }
    public void clearToken(String value) {
        try {
            Tasks.await(Identity.getAuthorizationClient(activity).clearToken(
                    ClearTokenRequest.builder().setToken(value).build()), 5, TimeUnit.SECONDS);
        } catch (Exception ignored) { /* A later explicit reconnect can still recover. */ }
    }
    private synchronized void finish(CountDownLatch current, String value) {
        if (!isCurrent(current)) return;
        token = value; failed = value == null; current.countDown();
    }
    public synchronized void close() { if (waiting != null) finish(waiting, null); }
}
