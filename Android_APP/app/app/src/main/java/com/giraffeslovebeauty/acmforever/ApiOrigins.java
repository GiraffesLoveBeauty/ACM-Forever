package com.giraffeslovebeauty.acmforever;

import android.content.SharedPreferences;
import java.net.URI;

/** Selects the business origin before any saved login or network request. */
final class ApiOrigins {
    static final String RELOGIN_NOTICE = "api_origin_changed";
    private static final String MIGRATED = "api_public_origin_migrated_v1";
    private static final String LEGACY_HOST = "cjluacmpanel.tail1b9e55.ts.net";

    private ApiOrigins() { }

    static String configure(SharedPreferences preferences, String defaultOrigin) {
        String fallback = ApiClient.checkedBaseUrl(defaultOrigin);
        String saved;
        SharedPreferences.Editor changes = preferences.edit();
        try {
            saved = ApiClient.checkedBaseUrl(preferences.getString("api_base_url", ""));
        } catch (IllegalArgumentException invalid) {
            saved = "";
            changes.remove("api_base_url");
        }
        boolean legacy = isLegacy(saved);
        boolean useDefault = saved.isEmpty() || legacy;
        String selected = useDefault ? fallback : saved;
        if (legacy) changes.remove("api_base_url");

        // Old installations normally have no explicit api_base_url. The one-time
        // marker distinguishes their encrypted session from a new public session.
        // An explicit custom origin, including the public origin, is left alone.
        if (useDefault && !selected.isEmpty()
                && (legacy || !preferences.getBoolean(MIGRATED, false))) {
            boolean hasCredentials = !preferences.getString("session_cipher", "").isEmpty()
                    || !preferences.getString("password_cipher", "").isEmpty();
            boolean publicPassword = selected.equals(preferences.getString("password_origin", ""));
            if (hasCredentials && (legacy || !publicPassword)) {
                changes.remove("session_cipher").remove("session_iv")
                        .remove("password_cipher").remove("password_iv")
                        .remove("password_origin").remove("password_account")
                        .putBoolean("auto_login", false).putBoolean("save_password", false)
                        .putBoolean(RELOGIN_NOTICE, true);
            }
            changes.putBoolean(MIGRATED, true);
        }
        changes.apply();
        return selected;
    }

    static boolean isLegacy(String value) {
        try {
            URI uri = new URI(value);
            return "https".equalsIgnoreCase(uri.getScheme())
                    && LEGACY_HOST.equalsIgnoreCase(uri.getHost())
                    && (uri.getPort() == -1 || uri.getPort() == 443)
                    && uri.getUserInfo() == null && uri.getQuery() == null && uri.getFragment() == null
                    && (uri.getPath().isEmpty() || "/".equals(uri.getPath()));
        } catch (Exception invalid) {
            return false;
        }
    }
}
