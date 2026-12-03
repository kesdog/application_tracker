package com.applicationtracker.phone;

import com.google.crypto.tink.subtle.Ed25519Sign;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class UpdateFeedTest {
    private JSONObject payload() throws Exception {
        String version = "2.0.0", name = "ApplicationTracker-2.0.0-android-universal.apk";
        JSONObject artifact = new JSONObject().put("name", name).put("url", "https://github.com/kesdog/application_tracker/releases/download/v2.0.0/" + name)
            .put("sha256", new String(new char[64]).replace('\0', 'a')).put("size", 123);
        return new JSONObject().put("schema", 1).put("client", "android").put("platform", "android").put("architecture", "universal")
            .put("version", version).put("commit", new String(new char[40]).replace('\0', 'a')).put("channel", "stable")
            .put("package_id", "com.applicationtracker.phone").put("version_code", 2).put("artifact", artifact);
    }
    private String envelope(JSONObject payload, Ed25519Sign.KeyPair key) throws Exception {
        byte[] raw = payload.toString().getBytes(StandardCharsets.UTF_8);
        return new JSONObject().put("payload", Base64.getEncoder().encodeToString(raw))
            .put("signature", Base64.getEncoder().encodeToString(new Ed25519Sign(key.getPrivateKey()).sign(raw))).toString();
    }
    @Test public void acceptsOnlyVerifiedNewPhonePackage() throws Exception {
        Ed25519Sign.KeyPair key = Ed25519Sign.KeyPair.newKeyPair();
        String publicKey = Base64.getEncoder().encodeToString(key.getPublicKey());
        String signed = envelope(payload(), key);
        assertEquals(2, UpdateFeed.verify(signed, publicKey, "com.applicationtracker.phone", 1).versionCode);
        assertNull(UpdateFeed.verify(signed, publicKey, "com.applicationtracker.phone", 2));
        assertThrows(Exception.class, () -> UpdateFeed.verify(signed, publicKey, "com.applicationtracker.phone.preview", 1));
        JSONObject desktop = payload().put("client", "desktop").put("platform", "windows");
        assertThrows(Exception.class, () -> UpdateFeed.verify(envelope(desktop, key), publicKey, "com.applicationtracker.phone", 1));
        JSONObject wrongFile = payload(); wrongFile.getJSONObject("artifact").put("url", "https://example.test/installer.exe");
        assertThrows(Exception.class, () -> UpdateFeed.verify(envelope(wrongFile, key), publicKey, "com.applicationtracker.phone", 1));
        String otherKey = Base64.getEncoder().encodeToString(Ed25519Sign.KeyPair.newKeyPair().getPublicKey());
        assertThrows(Exception.class, () -> UpdateFeed.verify(signed, otherKey, "com.applicationtracker.phone", 1));
    }
}
