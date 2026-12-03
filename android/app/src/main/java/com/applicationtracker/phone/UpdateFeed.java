package com.applicationtracker.phone;

import java.util.Base64;
import com.google.crypto.tink.subtle.Ed25519Verify;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

/** A phone accepts only a signed APK for its exact application ID. */
final class UpdateFeed {
    final String version, url, sha256;
    final int versionCode;
    final long size;
    private UpdateFeed(JSONObject payload) throws Exception {
        version = payload.getString("version");
        versionCode = payload.getInt("version_code");
        JSONObject artifact = payload.getJSONObject("artifact");
        url = artifact.getString("url"); sha256 = artifact.getString("sha256"); size = artifact.getLong("size");
    }
    static UpdateFeed verify(String envelope, String publicKey, String ownPackage, int currentCode) throws Exception {
        if (envelope.length() > 65536) throw new SecurityException("Update feed too large");
        JSONObject signed = new JSONObject(envelope);
        if (signed.length() != 2) throw new SecurityException("Invalid signed envelope");
        byte[] raw = Base64.getDecoder().decode(signed.getString("payload"));
        if (raw.length > 32768) throw new SecurityException("Update payload too large");
        new Ed25519Verify(Base64.getDecoder().decode(publicKey)).verify(Base64.getDecoder().decode(signed.getString("signature")), raw);
        JSONObject payload = new JSONObject(new String(raw, StandardCharsets.UTF_8));
        if (payload.length() != 10 || payload.getInt("schema") != 1 ||
            !payload.getString("client").equals("android") || !payload.getString("platform").equals("android") ||
            !payload.getString("architecture").equals("universal") || !payload.getString("channel").equals("stable") ||
            !payload.getString("package_id").equals("com.applicationtracker.phone") || !payload.getString("package_id").equals(ownPackage) ||
            !payload.getString("commit").matches("[0-9a-f]{40}")) throw new SecurityException("Update belongs to another client");
        UpdateFeed feed = new UpdateFeed(payload);
        String versionPattern = "(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)";
        String name = "ApplicationTracker-" + feed.version + "-android-universal.apk";
        if (!feed.version.matches(versionPattern) || payload.getJSONObject("artifact").length() != 4 ||
            !payload.getJSONObject("artifact").getString("name").equals(name) ||
            !feed.url.equals("https://github.com/kesdog/application_tracker/releases/download/v" + feed.version + "/" + name) ||
            !feed.sha256.matches("[0-9a-f]{64}") || feed.size <= 0 || feed.size > 536870912L || feed.versionCode < 1)
            throw new SecurityException("Wrong Android update artifact");
        return feed.versionCode > currentCode ? feed : null;
    }
}
