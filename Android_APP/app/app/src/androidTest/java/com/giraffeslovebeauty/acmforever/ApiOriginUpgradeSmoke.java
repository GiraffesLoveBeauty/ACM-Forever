package com.giraffeslovebeauty.acmforever;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.SharedPreferences;
import android.os.Bundle;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

/** Three separate processes: seed the published 1.0.3, upgrade, then cold-start again. No network. */
final class ApiOriginUpgradeSmoke {
    private static final String OLD = "https://cjluacmpanel.tail1b9e55.ts.net";
    private static final String PUBLIC = "https://acm.cjluacmpanle.top";
    private static final String ACCOUNT = "90000001";
    private static final String SECRET = "Synthetic-Local-Upgrade-Only!";
    private static final String NOTICE = "api_origin_changed";

    static void run(Instrumentation test, String mode) {
        Bundle result = new Bundle();
        try {
            AcmApplication app = (AcmApplication) test.getTargetContext().getApplicationContext();
            SharedPreferences prefs = app.getSharedPreferences("acmforever_settings", 0);
            SessionVault vault = app.vault();
            File proof = new File(app.getFilesDir(), "login-origin-upgrade-proof.txt");
            if ("originseed".equals(mode)) {
                check(OLD.equals(app.api().getBaseUrl()), "Seed must run on the original 1.0.3 default");
                prefs.edit().remove("api_base_url").remove("api_public_origin_migrated_v1").remove(NOTICE)
                        .putString("remembered_account", ACCOUNT).putBoolean("remember_account", true)
                        .putBoolean("auto_login", true).putInt("theme_primary", 0xff125678)
                        .putString("search_history", "[\"migration-proof\"]")
                        .putBoolean("app_update_automatic", false)
                        .putString("closure_cipher", "synthetic-receipt-proof")
                        .putString("closure_iv", "synthetic-receipt-iv").commit();
                check(vault.savePassword(OLD, ACCOUNT, SECRET), "Keystore must encrypt the old-origin password");
                check(vault.save(OLD, "synthetic-old-session"), "Keystore must encrypt the old-origin session");
                check(SECRET.equals(vault.readPassword(OLD, ACCOUNT)), "Seeded old password must decrypt");
                Files.write(proof.toPath(), "keep-private-file".getBytes(StandardCharsets.UTF_8));
            } else {
                check(PUBLIC.equals(app.api().getBaseUrl()), "Upgraded process must select the public origin");
                check(!app.api().isLoggedIn(), "Startup must not silently authenticate");
                check(ACCOUNT.equals(prefs.getString("remembered_account", "")), "Remembered account retained");
                check(prefs.getBoolean("remember_account", false), "Remember-account choice retained");
                check(prefs.getInt("theme_primary", 0) == 0xff125678, "Theme retained");
                check("[\"migration-proof\"]".equals(prefs.getString("search_history", "")), "History retained");
                check(!prefs.getBoolean("app_update_automatic", true), "Update choice retained");
                check("synthetic-receipt-proof".equals(prefs.getString("closure_cipher", "")), "Receipt retained");
                check("keep-private-file".equals(new String(Files.readAllBytes(proof.toPath()), StandardCharsets.UTF_8)), "Private file retained");
                if ("originverify".equals(mode)) {
                    for (String key : new String[]{"session_cipher","session_iv","password_cipher","password_iv","password_origin","password_account"})
                        check(!prefs.contains(key), "Old credentials removed: " + key);
                    check(!prefs.getBoolean("auto_login", true), "Old automatic login disabled");
                    check(prefs.getBoolean(NOTICE, false), "Relogin notice persists");
                    prefs.edit().putBoolean("auto_login", true).remove(NOTICE).commit();
                    check(vault.savePassword(PUBLIC, ACCOUNT, SECRET), "Public-origin password saved");
                    check(vault.save(PUBLIC, "synthetic-public-session"), "Public-origin session saved");
                } else if ("originrestart".equals(mode)) {
                    check(prefs.getBoolean("auto_login", false), "New automatic login retained on second start");
                    check(!prefs.getBoolean(NOTICE, false), "Migration notice not repeated");
                    check("synthetic-public-session".equals(vault.read(PUBLIC)), "New session decrypts after restart");
                    check(SECRET.equals(vault.readPassword(PUBLIC, ACCOUNT)), "New password decrypts after restart");
                    check(vault.readPassword(OLD, ACCOUNT).isEmpty(), "New password cannot be read for old origin");
                } else throw new IllegalArgumentException("Unknown upgrade stage");
            }
            result.putString("stream", "PASS " + mode + ": real Keystore and process migration, no network\n");
            test.finish(Activity.RESULT_OK, result);
        } catch (Exception | AssertionError error) {
            result.putString("stream", "FAIL " + mode + ": " + error + "\n");
            test.finish(Activity.RESULT_CANCELED, result);
        }
    }

    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
}
