package com.applicationtracker.phone;

/** Fixed provider endpoints and document formats; never proxy arbitrary URLs. */
final class PhoneServicePolicy {
    static final int MAX_FILE = 2 * 1024 * 1024;
    static String endpoint(String provider, String action) {
        if (!action.equals("models") && !action.equals("generate")) throw new IllegalArgumentException();
        if (provider.equals("chatgpt")) return "https://api.openai.com/v1/" + (action.equals("models") ? "models" : "responses");
        if (provider.equals("claude")) return "https://api.anthropic.com/v1/" + (action.equals("models") ? "models" : "messages");
        throw new IllegalArgumentException();
    }
    static boolean safeFile(String name, String mime, int length) {
        return length > 0 && length <= MAX_FILE &&
            ((name.equals("motivation-letter.pdf") && mime.equals("application/pdf")) ||
             (name.equals("motivation-letter.txt") && mime.equals("text/plain")));
    }
}
