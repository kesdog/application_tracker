package com.applicationtracker.workspace;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Encrypted app-private values. The encryption key never leaves Android Keystore. */
public final class AndroidSecrets {
    private static final String ALIAS = "application-tracker-workspace-secrets-v1";
    private final SharedPreferences preferences;
    public AndroidSecrets(Context context) {
        preferences = context.getApplicationContext().getSharedPreferences("workspace-secrets", Context.MODE_PRIVATE);
    }
    private SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (!store.containsAlias(ALIAS)) {
            KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            generator.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            generator.generateKey();
        }
        return (SecretKey) store.getKey(ALIAS, null);
    }
    public synchronized String get(String reference) throws Exception {
        String encoded = preferences.getString(reference, null);
        if (encoded == null) return null;
        byte[] value = Base64.decode(encoded, Base64.NO_WRAP);
        if (value.length < 29) throw new IllegalStateException("Invalid encrypted value");
        byte[] iv = java.util.Arrays.copyOfRange(value, 0, 12);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, iv));
        cipher.updateAAD(reference.getBytes(StandardCharsets.UTF_8));
        return new String(cipher.doFinal(value, 12, value.length - 12), StandardCharsets.UTF_8);
    }
    public synchronized void put(String reference, String value) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        cipher.updateAAD(reference.getBytes(StandardCharsets.UTF_8));
        byte[] encrypted = cipher.doFinal(value.getBytes(StandardCharsets.UTF_8));
        byte[] iv = cipher.getIV(), result = new byte[iv.length + encrypted.length];
        System.arraycopy(iv, 0, result, 0, iv.length);
        System.arraycopy(encrypted, 0, result, iv.length, encrypted.length);
        if (!preferences.edit().putString(reference, Base64.encodeToString(result, Base64.NO_WRAP)).commit()) throw new IllegalStateException("Could not save encrypted value");
    }
    public synchronized void delete(String reference) {
        if (!preferences.edit().remove(reference).commit()) throw new IllegalStateException("Could not remove encrypted value");
    }
}
