package com.applicationtracker.phone;

import org.junit.Test;
import static org.junit.Assert.*;

public class PhoneServicePolicyTest {
    @Test public void restrictsNetworkToExplicitAiOperations() {
        assertEquals("https://api.openai.com/v1/responses", PhoneServicePolicy.endpoint("chatgpt", "generate"));
        assertEquals("https://api.anthropic.com/v1/models", PhoneServicePolicy.endpoint("claude", "models"));
        for (String provider : new String[]{"https://evil.invalid", "google", "CHATGPT"}) {
            try { PhoneServicePolicy.endpoint(provider, "generate"); fail(); } catch (IllegalArgumentException expected) { }
        }
        try { PhoneServicePolicy.endpoint("chatgpt", "../files"); fail(); } catch (IllegalArgumentException expected) { }
    }
    @Test public void exportsOnlyBoundedLetterDocuments() {
        assertTrue(PhoneServicePolicy.safeFile("motivation-letter.pdf", "application/pdf", 20));
        assertTrue(PhoneServicePolicy.safeFile("motivation-letter.txt", "text/plain", PhoneServicePolicy.MAX_FILE));
        assertFalse(PhoneServicePolicy.safeFile("../letter.pdf", "application/pdf", 20));
        assertFalse(PhoneServicePolicy.safeFile("motivation-letter.pdf", "text/html", 20));
        assertFalse(PhoneServicePolicy.safeFile("motivation-letter.txt", "text/plain", PhoneServicePolicy.MAX_FILE + 1));
    }
}
