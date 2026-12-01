package com.giraffeslovebeauty.acmforever;

import android.content.SharedPreferences;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLConnection;
import java.net.URLStreamHandler;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.Before;
import org.junit.BeforeClass;
import org.junit.Test;
import static org.junit.Assert.*;

/** Native client regressions. Fake HTTPS responses and preferences never enter the APK. */
public class LoginStateTest {
    private static int logoutStatus;
    private static int pdfStatus;
    private static byte[] pdfBody;
    private static int loginStatus,meStatus,opens,loginRequests,readStatus;
    private static int capabilitiesStatus;
    private static boolean dnsFailure;
    private static java.util.function.Function<URL,String> response;
    private static FakeConnection lastConnection;
    private TestApplication application;
    private ApiClient api;

    @BeforeClass public static void installTransport() {
        URL.setURLStreamHandlerFactory(protocol -> "https".equals(protocol) ? new URLStreamHandler() {
            @Override protected URLConnection openConnection(URL url) throws java.io.IOException {
                if (dnsFailure) throw new java.net.UnknownHostException("synthetic.test.invalid");
                return lastConnection = new FakeConnection(url);
            }
        } : null);
    }

    @Before public void login() throws Exception {
        logoutStatus = 200;
        loginStatus=200;meStatus=200;readStatus=200;opens=0;loginRequests=0;response=null;
        capabilitiesStatus=404;
        dnsFailure=false;
        pdfStatus=200;pdfBody="%PDF-1.4\ntransport-test".getBytes(StandardCharsets.US_ASCII);
        application = new TestApplication();
        application.onCreate();
        api = application.api();
        api.setBaseUrl("https://test.invalid");
        api.setNetworkAvailable(() -> true);
        api.login("90000001", "Synthetic-Password!");
        assertTrue(api.isAdministrator());
        assertFalse(api.exportSession().isEmpty());
    }

    @Test public void applicationInitializesSavedApiOriginOnce() {
        TestApplication configured=new TestApplication();
        configured.preferences.edit().putString("api_base_url","https://saved.test.invalid/").apply();
        configured.onCreate();
        assertEquals("https://saved.test.invalid",configured.api().getBaseUrl());
        assertEquals("https://saved.test.invalid/",configured.preferences.getString("api_base_url",""));
        assertSame(configured.api(),configured.api());
    }

    @Test public void applicationRemovesInvalidSavedApiOrigin() {
        TestApplication configured=new TestApplication();
        configured.preferences.edit().putString("api_base_url","https://saved.test.invalid/api").apply();
        configured.onCreate();
        assertFalse(configured.preferences.contains("api_base_url"));
        // Android's resource stub returns null here; initialization still must discard
        // the invalid persisted origin before it can be reused by any Activity.
        assertEquals("",configured.api().getBaseUrl());
    }

    private static final String PUBLIC_ORIGIN = "https://acm.cjluacmpanle.top";
    private static final String OLD_ORIGIN = "https://cjluacmpanel.tail1b9e55.ts.net";

    private MemoryPreferences oldInstall() {
        MemoryPreferences prefs = new MemoryPreferences();
        prefs.edit().putString("remembered_account", "90000001").putBoolean("remember_account", true)
                .putBoolean("auto_login", true).putBoolean("save_password", true)
                .putString("session_cipher", "old-session").putString("session_iv", "old-session-iv")
                .putString("password_cipher", "old-password").putString("password_iv", "old-password-iv")
                .putString("password_origin", OLD_ORIGIN).putString("password_account", "90000001")
                .putString("closure_cipher", "keep-existing-receipt").putString("closure_iv", "receipt-iv")
                .putString("bg_mode", "image").putInt("theme_primary", 0xff123456)
                .putString("search_history", "kept-history").putBoolean("app_update_automatic", false)
                .putString("app_update_url", "https://updates.test.invalid/update.json")
                .putString("local_themes", "keep-themes").putString("module_downloads", "keep-modules").apply();
        return prefs;
    }

    @Test public void implicitOldDefaultMigratesBeforeAnyNetworkAndPreservesLocalData() {
        MemoryPreferences prefs = oldInstall();
        int before = opens;
        assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
        assertEquals(before, opens);
        assertFalse(prefs.contains("api_base_url"));
        for (String key : new String[]{"session_cipher","session_iv","password_cipher","password_iv","password_origin","password_account"})
            assertFalse(key, prefs.contains(key));
        assertFalse(prefs.getBoolean("auto_login", true));
        assertFalse(prefs.getBoolean("save_password", true));
        assertTrue(prefs.getBoolean(ApiOrigins.RELOGIN_NOTICE, false));
        assertEquals("90000001", prefs.getString("remembered_account", ""));
        assertTrue(prefs.getBoolean("remember_account", false));
        assertEquals("image", prefs.getString("bg_mode", ""));
        assertEquals(0xff123456, prefs.getInt("theme_primary", 0));
        assertEquals("kept-history", prefs.getString("search_history", ""));
        assertEquals("keep-themes", prefs.getString("local_themes", ""));
        assertEquals("keep-modules", prefs.getString("module_downloads", ""));
        assertEquals("keep-existing-receipt", prefs.getString("closure_cipher", ""));
        assertEquals("receipt-iv", prefs.getString("closure_iv", ""));
        assertFalse(prefs.getBoolean("app_update_automatic", true));
        assertEquals("https://updates.test.invalid/update.json", prefs.getString("app_update_url", ""));
    }

    @Test public void explicitlySavedOldDefaultMigratesIncludingEquivalentHttpsSpelling() {
        for (String old : new String[]{OLD_ORIGIN, OLD_ORIGIN + "/", " HTTPS://CJLUACMPANEL.TAIL1B9E55.TS.NET:443/ "}) {
            MemoryPreferences prefs = oldInstall();
            prefs.edit().putString("api_base_url", old).apply();
            assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
            assertFalse(prefs.contains("api_base_url"));
            assertFalse(prefs.contains("password_cipher"));
            assertTrue(prefs.getBoolean(ApiOrigins.RELOGIN_NOTICE, false));
        }
    }

    @Test public void freshInstallUsesPublicOriginWithoutReloginNoticeOrRequests() {
        MemoryPreferences prefs = new MemoryPreferences();
        int before = opens;
        assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
        assertFalse(prefs.getBoolean(ApiOrigins.RELOGIN_NOTICE, false));
        assertEquals(before, opens);
    }

    @Test public void migrationOnlyRunsOnceAndKeepsTheNextPublicSession() {
        MemoryPreferences prefs = oldInstall();
        ApiOrigins.configure(prefs, PUBLIC_ORIGIN);
        // Simulate a successful opt-in public login and a subsequent cold start.
        prefs.edit().remove(ApiOrigins.RELOGIN_NOTICE).putBoolean("auto_login", true)
                .putString("session_cipher", "public-session").putString("session_iv", "public-iv").apply();
        assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
        assertEquals("public-session", prefs.getString("session_cipher", ""));
        assertTrue(prefs.getBoolean("auto_login", false));
        assertFalse(prefs.getBoolean(ApiOrigins.RELOGIN_NOTICE, false));
    }

    @Test public void existingPublicPasswordIsNotDestroyedWhenUsingTheNewDefault() {
        MemoryPreferences prefs = oldInstall();
        prefs.edit().putString("password_origin", PUBLIC_ORIGIN).apply();
        assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
        assertTrue(prefs.contains("password_cipher"));
        assertTrue(prefs.getBoolean("auto_login", false));
        assertFalse(prefs.getBoolean(ApiOrigins.RELOGIN_NOTICE, false));
    }

    @Test public void migrationHandlesSessionOnlyInstallWithoutReplayingIt() {
        MemoryPreferences prefs = new MemoryPreferences();
        prefs.edit().putBoolean("auto_login", true).putString("session_cipher", "old-session").apply();
        assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
        assertFalse(prefs.contains("session_cipher"));
        assertFalse(prefs.getBoolean("auto_login", true));
    }

    @Test public void customOriginsAndTheirCredentialsRemainUntouched() {
        for (String custom : new String[]{"https://custom.test.invalid/", PUBLIC_ORIGIN,
                OLD_ORIGIN + ":8443", "https://cjluacmpanel.tail1b9e55.ts.net.example.invalid"}) {
            MemoryPreferences prefs = oldInstall();
            prefs.edit().putString("api_base_url", custom).apply();
            Map<String,?> before = prefs.getAll();
            assertEquals(ApiClient.checkedBaseUrl(custom), ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
            assertEquals(before, prefs.getAll());
        }
    }

    @Test public void invalidStoredUrlFallsBackWithoutAcceptingAnApiPathOrCredentials() {
        for (String invalid : new String[]{PUBLIC_ORIGIN + "/api", "http://custom.test.invalid", "https://user:pass@custom.test.invalid"}) {
            MemoryPreferences prefs = new MemoryPreferences();
            prefs.edit().putString("api_base_url", invalid).apply();
            assertEquals(PUBLIC_ORIGIN, ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
            assertFalse(prefs.contains("api_base_url"));
        }
    }

    @Test public void migratedManualLoginUsesOnlyTheSelectedOriginAndNewCookie() throws Exception {
        MemoryPreferences prefs = oldInstall();
        ApiClient client = new ApiClient();
        client.setBaseUrl(ApiOrigins.configure(prefs, PUBLIC_ORIGIN));
        client.setNetworkAvailable(() -> true);
        java.util.List<String> paths = new java.util.ArrayList<>();
        response = url -> {
            assertEquals("acm.cjluacmpanle.top", url.getHost());
            paths.add(url.getPath());
            if (url.getPath().equals("/api/auth/login")) {
                String cookie = lastConnection.getRequestProperty("Cookie");
                assertTrue(cookie == null || cookie.isEmpty());
                assertNull(lastConnection.getRequestProperty("X-CSRF-Token"));
                return "{}";
            }
            assertTrue(lastConnection.getRequestProperty("Cookie").contains("synthetic-session"));
            return "{\"authenticated\":true,\"csrf_token\":\"new-csrf\",\"role\":\"member\"}";
        };
        client.login("90000001", "Synthetic-Password!");
        assertTrue(client.isLoggedIn());
        assertEquals(java.util.Arrays.asList("/api/auth/login", "/api/auth/me"), paths);
    }

    @Test public void dnsFailureIsDistinctFromTimeoutAndServerError() {
        assertEquals("服务器域名无法解析", FailureState.title(new java.net.UnknownHostException("test.invalid")));
        assertEquals("请求超时", FailureState.title(new java.net.SocketTimeoutException()));
        assertEquals("安全连接失败", FailureState.title(new javax.net.ssl.SSLException("test")));
        assertEquals("无法连接服务器", FailureState.title(new java.net.ConnectException()));
        assertEquals("服务器异常", FailureState.title(new ApiClient.ApiException(503, "test", false)));
        for (Exception failure : new Exception[]{new java.net.UnknownHostException("synthetic.test.invalid"),
                new java.net.SocketTimeoutException(), new javax.net.ssl.SSLException("test"),
                new java.net.ConnectException(), new ApiClient.NoNetworkException(),
                new ApiClient.ApiException(503, "test", false)}) {
            assertTrue(FailureState.title(failure), PageRefresh.isConnectionFailure(FailureState.title(failure)));
        }
        for (int status : new int[]{400,401,403,404,410,422,429}) {
            assertFalse("HTTP " + status, PageRefresh.isConnectionFailure(
                    FailureState.title(new ApiClient.ApiException(status, "test", false))));
        }
    }

    @Test public void dnsReadKeepsTheCachedPreviewAndRecoveryReplacesIt() throws Exception {
        String path = "/api/test-dns-cache";
        response = url -> "{\"value\":7}";
        api.getObject(path);
        api.beginReadCycle();
        dnsFailure = true;
        try {
            api.getObject(path);
            fail("Expected synthetic DNS failure");
        } catch (java.net.UnknownHostException expected) {
            assertSame("MainActivity.present must see the failed network read", expected, api.readIssue());
            assertTrue("Cached read must follow PageRefresh.failure and retry", PageRefresh.isConnectionFailure(FailureState.title(api.readIssue())));
        }
        api.beginReplay();
        try {
            assertEquals(7, api.getObject(path).getInt("value"));
            assertTrue(api.replayReady());
        } finally { api.endReplay(); }
        dnsFailure = false;
        response = url -> "{\"value\":9}";
        api.beginReadCycle();
        assertNull(api.readIssue());
        assertEquals(9, api.getObject(path).getInt("value"));
        assertNull(api.readIssue());
        api.beginReplay();
        try { assertEquals(9, api.getObject(path).getInt("value")); }
        finally { api.endReplay(); }
    }

    @Test public void uncachedDnsReadFlagsConnectionFailureWithoutInventingContent() throws Exception {
        String path = "/api/test-dns-uncached";
        api.beginReadCycle();
        dnsFailure = true;
        try {
            api.getObject(path);
            fail("Expected synthetic DNS failure");
        } catch (java.net.UnknownHostException expected) {
            assertSame(expected, api.readIssue());
            assertTrue("User action must reach PageRefresh.actionFailure", PageRefresh.isConnectionFailure(FailureState.title(api.readIssue())));
        }
        api.beginReplay();
        try {
            assertThrows(ApiClient.CacheMissException.class, () -> api.getObject(path));
            assertFalse(api.replayReady());
        } finally { api.endReplay(); }
    }

    @Test public void manualLoginKeepsSharedClientAndNeverStoresPassword() {
        assertFalse(application.preferences.getBoolean("save_password", false));
        assertFalse(application.preferences.contains("password_cipher"));
        // Any screen in the same process receives the already authenticated client.
        assertSame(api, application.api());
        assertTrue(application.api().isLoggedIn());
    }

    @Test public void persistentServerCookieRestoresSessionWithoutPassword() throws Exception {
        String saved=api.exportSession();ApiClient restored=new ApiClient();restored.setBaseUrl(api.getBaseUrl());
        assertTrue(restored.restoreSession(saved));restored.refreshSession();assertTrue(restored.isLoggedIn());
        assertTrue(lastConnection.getRequestProperty("Cookie").contains("synthetic-session"));
        ApiClient other=new ApiClient();other.setBaseUrl("https://other.invalid");assertFalse(other.restoreSession(saved));assertFalse(other.isLoggedIn());
    }

    @Test public void offlineLogoutClearsSessionAndSavedLogin() throws Exception {
        seedSavedLogin();
        api.setNetworkAvailable(() -> false);
        try { api.logout(); fail("Expected offline failure"); }
        catch (ApiClient.NoNetworkException expected) { }
        assertLoggedOut();
    }

    @Test public void serverErrorLogoutClearsSessionAndSavedLogin() throws Exception {
        seedSavedLogin();
        logoutStatus = 500;
        try { api.logout(); fail("Expected server failure"); }
        catch (ApiClient.ApiException expected) { assertEquals(500, expected.status); }
        assertLoggedOut();
    }

    @Test public void successfulAndRepeatedLogoutClearSessionAndSavedLogin() throws Exception {
        seedSavedLogin();
        api.logout();
        assertEquals("/api/auth/logout", lastConnection.getURL().getPath());
        assertEquals("synthetic-csrf", lastConnection.getRequestProperty("X-CSRF-Token"));
        assertLoggedOut();
        api.logout();
        assertLoggedOut();
    }

    @Test public void encodingPreservesUnicodeAndSeparatesQueryFromPathSegments() {
        assertEquals("%E4%B8%AD%E6%96%87+%2B%26%2F%3F%23", UrlEncoding.form("中文 +&/?#"));
        assertEquals("/api/me/problems/luogu/a%20b%2Fc%2B", ApiClient.problemPath("luogu", "a b/c+"));
    }

    @Test public void pdfUsesAuthenticatedSameOriginWithoutRedirects() throws Exception {
        java.io.File file=java.io.File.createTempFile("acm-pdf-test-",".pdf");
        try {
            api.downloadPdf("luogu","P 1000",file);
            assertArrayEquals(pdfBody,java.nio.file.Files.readAllBytes(file.toPath()));
            assertEquals("/api/me/problems/luogu/P%201000/statement.pdf",lastConnection.getURL().getPath());
            assertEquals("application/pdf",lastConnection.getRequestProperty("Accept"));
            assertTrue(lastConnection.getRequestProperty("Cookie").contains("synthetic-session"));
            assertFalse(lastConnection.getInstanceFollowRedirects());
        } finally { file.delete(); }
    }

    @Test public void loginChoicesEnableDependenciesAndClearThemInReverse() {
        LoginOptions choices=new LoginOptions(false,false,false).change("automatic",true);
        assertTrue(choices.account&&choices.password&&choices.automatic);
        choices=choices.change("password",false);assertTrue(choices.account);assertFalse(choices.password||choices.automatic);
        choices=choices.change("password",true).change("account",false);assertFalse(choices.account||choices.password||choices.automatic);
    }

    @Test public void startupPreservesOptedInEncryptedPasswordEntries() {
        seedSavedLogin();application.onCreate();assertTrue(application.preferences.contains("password_cipher"));
        assertTrue(application.preferences.getBoolean("save_password",false));
    }

    private ApiClient fresh(){ApiClient client=new ApiClient();client.setBaseUrl("https://test.invalid");client.setNetworkAvailable(()->true);return client;}
    private static final class Stored implements LoginRecovery.StoredLogin {
        boolean enabled=true,invalid;String saved="",secret="Synthetic-Password!";
        public boolean automatic(){return enabled;}public String session(){return saved;}public String account(){return "90000001";}
        public String password(){return secret;}public void clearSession(){saved="";}public void invalidPassword(){invalid=true;enabled=false;secret="";}
    }
    @Test public void automaticRecoveryHonorsOptOutAndPrefersExistingSession() throws Exception {
        Stored stored=new Stored();stored.saved=api.exportSession();stored.enabled=false;ApiClient cold=fresh();int before=opens;
        assertFalse(LoginRecovery.restore(cold,stored));assertEquals(before,opens);
        stored.enabled=true;loginRequests=0;assertTrue(LoginRecovery.restore(cold,stored));assertEquals(0,loginRequests);
        stored.enabled=false;assertTrue(LoginRecovery.restore(cold,stored));assertTrue(cold.isLoggedIn());
    }
    @Test public void expiredSessionFallsBackToSavedPasswordOnceAndBadPasswordDisablesAutomatic() throws Exception {
        Stored stored=new Stored();stored.saved=api.exportSession();meStatus=401;loginRequests=0;
        assertTrue(LoginRecovery.restore(fresh(),stored));assertEquals(1,loginRequests);
        stored=new Stored();loginStatus=401;try{LoginRecovery.restore(fresh(),stored);fail("Bad password");}catch(ApiClient.ApiException expected){assertEquals(401,expected.status);}
        assertTrue(stored.invalid);assertFalse(stored.enabled);assertEquals("",stored.secret);
    }
    @Test public void serverFailureDoesNotReplayPasswordOrEraseIt() throws Exception {
        Stored stored=new Stored();stored.saved=api.exportSession();meStatus=500;loginRequests=0;
        try{LoginRecovery.restore(fresh(),stored);fail("Server error");}catch(ApiClient.ApiException expected){assertEquals(500,expected.status);}
        assertEquals(0,loginRequests);assertTrue(stored.enabled);assertFalse(stored.secret.isEmpty());
    }
    @Test public void cachedReadsAreImmediateImmutableAndInvalidatedByLogout() throws Exception {
        response=url->"{\"value\":1}";assertEquals(1,api.getObject("/api/test-cache").getInt("value"));int before=opens;
        api.beginReplay();try{org.json.JSONObject first=api.getObject("/api/test-cache");first.put("value",99);assertEquals(1,api.getObject("/api/test-cache").getInt("value"));assertTrue(api.replayReady());}finally{api.endReplay();}
        assertEquals(before,opens);api.logout();api.beginReplay();try{api.getObject("/api/test-cache");fail("Stale private response");}catch(ApiClient.CacheMissException expected){}finally{api.endReplay();}
    }
    @Test public void responseCacheEvictsWithinBudgetAndRemovesAffectedDrafts() throws Exception {
        ResponseCache cache=new ResponseCache(35);cache.put("/api/forum/drafts",new org.json.JSONObject().put("value","one"));cache.put("other",new org.json.JSONObject().put("value","two"));
        cache.removeContaining("/api/forum/drafts");assertNull(cache.get("/api/forum/drafts"));assertNotNull(cache.get("other"));
        cache.put("large",new org.json.JSONObject().put("value","0123456789012345678901234567890123456789"));assertNull(cache.get("large"));
    }
    @Test public void missingSectionReplaysAlongsideCachedDataAndRecoversWhenApiAppears() throws Exception {
        response=url->"{\"value\":7}";api.getObject("/api/test-good");readStatus=404;
        try{api.getObject("/api/test-missing");fail("Expected missing API");}catch(ApiClient.ApiException expected){assertEquals(404,expected.status);}
        int before=opens;api.beginReplay();try{
            assertEquals(7,api.getObject("/api/test-good").getInt("value"));
            try{api.getObject("/api/test-missing");fail("Expected cached missing API");}catch(ApiClient.ApiException expected){assertEquals(404,expected.status);}
            assertTrue(api.replayReady());
        }finally{api.endReplay();}
        assertEquals(before,opens);readStatus=200;api.getObject("/api/test-missing");
        api.beginReplay();try{assertEquals(7,api.getObject("/api/test-missing").getInt("value"));assertTrue(api.replayReady());}finally{api.endReplay();}
        api.logout();api.beginReplay();try{api.getObject("/api/test-missing");fail("Failure and data caches must clear on logout");}catch(ApiClient.CacheMissException expected){}finally{api.endReplay();}
    }
    @Test public void zeroAcFallbackRecalculatesTotalsAndPageAfterFiltering() throws Exception {
        response=url->{try{org.json.JSONArray rows=new org.json.JSONArray();for(int i=0;i<32;i++)rows.put(new org.json.JSONObject().put("name","test-"+i).put("total_count",i%2==0?0:100-i));return new org.json.JSONObject().put("rows",rows).put("total",32).put("page",2).toString();}catch(Exception e){throw new RuntimeException(e);}};
        org.json.JSONObject result=api.leaderboard("7","total_count","atcoder","",2,10);
        assertEquals(16,result.getInt("total"));assertEquals(2,result.getInt("page"));assertEquals(6,result.getJSONArray("rows").length());
        for(int i=0;i<result.getJSONArray("rows").length();i++)assertTrue(result.getJSONArray("rows").getJSONObject(i).getInt("total_count")>0);
        assertTrue(lastConnection.getURL().getQuery().contains("positive_only=1"));
        assertEquals("/api/community/leaderboard",lastConnection.getURL().getPath());
    }

    private static String mobileCapabilities(){return "{\"api_version\":1,\"features\":{\"public_member_ids\":true,\"member_profiles\":true,\"member_posts\":true}}";}

    @Test public void mobileLeaderboardIdentityOpensTheActualMemberProfileAndPosts() throws Exception {
        capabilitiesStatus=200;String id="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        java.util.List<String> requested=new java.util.ArrayList<>();
        response=url->{requested.add(url.getPath());
            if(url.getPath().endsWith("/capabilities"))return mobileCapabilities();
            if(url.getPath().equals("/api/mobile/v1/leaderboard"))return "{\"positive_only\":true,\"rows\":[{\"public_member_id\":\""+id+"\",\"total_count\":3}],\"total\":1,\"page\":1}";
            if(url.getPath().equals("/api/mobile/v1/members/"+id))return "{\"public_member_id\":\""+id+"\",\"name\":\"Member from leaderboard\"}";
            if(url.getPath().equals("/api/mobile/v1/members/"+id+"/posts"))return "{\"rows\":[],\"total\":0}";
            throw new AssertionError("Unexpected API: "+url);
        };
        org.json.JSONObject ranks=api.leaderboard("30","cf_count","codeforces,atcoder","a&中文",1,20);
        assertTrue(lastConnection.getURL().getQuery().contains("search=a%26%E4%B8%AD%E6%96%87"));
        String selected=ranks.getJSONArray("rows").getJSONObject(0).getString("public_member_id");
        assertEquals("Member from leaderboard",api.memberProfile(selected).getString("name"));
        assertEquals(0,api.memberPosts(selected,1).getInt("total"));
        assertEquals(java.util.Arrays.asList("/api/mobile/v1/capabilities","/api/mobile/v1/leaderboard","/api/mobile/v1/members/"+id,"/api/mobile/v1/members/"+id+"/posts"),requested);
    }

    @Test public void mobileCompatibilityPaginationKeepsTheSameEndpointAndPublicIds() throws Exception {
        capabilitiesStatus=200;java.util.List<URL> ranks=new java.util.ArrayList<>();
        response=url->{if(url.getPath().endsWith("/capabilities"))return mobileCapabilities();
            assertEquals("/api/mobile/v1/leaderboard",url.getPath());ranks.add(url);
            String id=url.getQuery().contains("&page=2&")?"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
            return "{\"rows\":[{\"public_member_id\":\""+id+"\",\"total_count\":1},{\"total_count\":0}],\"total\":101}";
        };
        org.json.JSONObject result=api.leaderboard("all","total_count","atcoder","",1,10);
        assertEquals(3,ranks.size());assertEquals(2,result.getInt("total"));
        assertEquals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",result.getJSONArray("rows").getJSONObject(0).getString("public_member_id"));
        assertEquals("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",result.getJSONArray("rows").getJSONObject(1).getString("public_member_id"));
        for(int i=1;i<ranks.size();i++)assertTrue(ranks.get(i).getQuery().contains("page_size=100"));
    }

    @Test public void mobileForumReadsRetainAuthorIdentityAndNotificationComment() throws Exception {
        capabilitiesStatus=200;String id="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
        java.util.List<String> requested=new java.util.ArrayList<>();
        response=url->{requested.add(url.getFile());
            switch(url.getPath()){
                case "/api/mobile/v1/capabilities":return mobileCapabilities();
                case "/api/mobile/v1/forum/posts":return "{\"rows\":[{\"id\":8,\"author_public_member_id\":\""+id+"\"}]}";
                case "/api/mobile/v1/forum/posts/8":return "{\"id\":8,\"author_public_member_id\":\""+id+"\",\"comments\":[{\"id\":17}]}";
                case "/api/mobile/v1/members/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb":return "{\"public_member_id\":\""+id+"\",\"name\":\"Forum author\"}";
                case "/api/mobile/v1/members/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/posts":return "{\"rows\":[{\"id\":8}],\"total\":1}";
                default:throw new AssertionError("Unexpected API: "+url);
            }
        };
        org.json.JSONObject list=api.getObject(api.publicPostsPath("?page=2&q=a%26%E4%B8%AD%E6%96%87&category=help"));
        String author=list.getJSONArray("rows").getJSONObject(0).getString("author_public_member_id");
        org.json.JSONObject detail=api.getObject(api.publicPostsPath("/8?comment_id=17"));
        assertEquals(author,detail.getString("author_public_member_id"));
        assertEquals(17,detail.getJSONArray("comments").getJSONObject(0).getInt("id"));
        assertEquals("Forum author",api.memberProfile(author).getString("name"));
        assertEquals(8,api.memberPosts(author,1).getJSONArray("rows").getJSONObject(0).getInt("id"));
        assertEquals(java.util.Arrays.asList("/api/mobile/v1/capabilities","/api/mobile/v1/forum/posts?page=2&q=a%26%E4%B8%AD%E6%96%87&category=help","/api/mobile/v1/forum/posts/8?comment_id=17","/api/mobile/v1/members/"+id,"/api/mobile/v1/members/"+id+"/posts?page=1&page_size=12"),requested);
    }

    @Test public void legacyForumReadsKeepContentAndCommentTargetWithoutInventingIdentity() throws Exception {
        for(int status:new int[]{200,404,405}){
            capabilitiesStatus=status;ApiClient client=fresh();
            response=url->{if(url.getPath().endsWith("/capabilities"))return "{\"api_version\":1,\"features\":{\"public_member_ids\":false}}";
                if(url.getPath().equals("/api/forum/posts"))return "{\"rows\":[{\"id\":8,\"title\":\"Legacy topic\"}]}";
                assertEquals("/api/forum/posts/8?comment_id=17",url.getFile());return "{\"id\":8,\"body\":\"Legacy content\",\"comments\":[{\"id\":17}]}";};
            org.json.JSONObject row=client.getObject(client.publicPostsPath("?page=1")).getJSONArray("rows").getJSONObject(0);
            assertEquals("Legacy topic",row.getString("title"));assertFalse(row.has("author_public_member_id"));
            org.json.JSONObject detail=client.getObject(client.publicPostsPath("/8?comment_id=17"));
            assertEquals("Legacy content",detail.getString("body"));assertFalse(detail.has("author_public_member_id"));
            assertEquals(17,detail.getJSONArray("comments").getJSONObject(0).getInt("id"));
        }
    }

    @Test public void explicitUnsupportedMobileIdentityUsesOrdinaryLeaderboard() throws Exception {
        capabilitiesStatus=200;
        response=url->{if(url.getPath().endsWith("/capabilities"))return "{\"api_version\":1,\"features\":{\"public_member_ids\":false}}";
            assertEquals("/api/community/leaderboard",url.getPath());return "{\"positive_only\":true,\"rows\":[],\"total\":0}";};
        assertEquals(0,api.leaderboard("7","total_count","codeforces","",1,20).getInt("total"));
    }

    @Test public void absentCapabilities404Or405FallsBackWithoutInventingMemberIds() throws Exception {
        for(int status:new int[]{404,405}){
            capabilitiesStatus=status;
            response=url->{if(url.getPath().endsWith("/capabilities"))return "{}";
                assertEquals("/api/community/leaderboard",url.getPath());return "{\"positive_only\":true,\"rows\":[{\"name\":\"Legacy member\",\"total_count\":1}],\"total\":1}";};
            org.json.JSONObject row=fresh().leaderboard("7","total_count","codeforces","",1,20).getJSONArray("rows").getJSONObject(0);
            assertFalse(row.has("public_member_id"));
        }
    }

    @Test public void pdfRejectsHtmlAndDistinguishesMissingApiFromExpiredSession() throws Exception {
        java.io.File file=java.io.File.createTempFile("acm-pdf-test-",".pdf");
        try {
            pdfBody="<html>login</html>".getBytes(StandardCharsets.UTF_8);
            try{api.downloadPdf("luogu","P1000",file);fail("HTML is not a PDF");}
            catch(java.io.IOException expected){assertTrue(expected.getMessage().contains("PDF"));}
            pdfStatus=404;pdfBody="{}".getBytes(StandardCharsets.UTF_8);
            try{api.downloadPdf("luogu","P1000",file);fail("Missing API");}
            catch(ApiClient.ApiException expected){assertEquals(404,expected.status);assertFalse(expected.missingContent);}
            assertTrue(api.isLoggedIn());pdfStatus=401;
            try{api.downloadPdf("luogu","P1000",file);fail("Expired session");}
            catch(ApiClient.ApiException expected){assertEquals(401,expected.status);}
            assertFalse(api.isLoggedIn());
        } finally { file.delete(); }
    }

    private void seedSavedLogin() {
        application.preferences.edit().putBoolean("auto_login", true).putBoolean("save_password", true)
                .putString("session_cipher", "test-only-cipher").putString("session_iv", "test-only-iv")
                .putString("password_cipher", "test-only-cipher").putString("password_iv", "test-only-iv").apply();
    }

    private void assertLoggedOut() throws Exception {
        assertFalse(api.isLoggedIn());
        assertFalse(api.isAdministrator());
        assertFalse(api.requiresPasswordChange());
        assertEquals("", api.exportSession());
        assertFalse(application.preferences.getBoolean("auto_login", true));
        assertFalse(application.preferences.getBoolean("save_password", true));
        for (String key : new String[]{"session_cipher", "session_iv", "password_cipher", "password_iv"})
            assertFalse(key, application.preferences.contains(key));
        api.setNetworkAvailable(() -> true);
        api.getObject("/api/test-probe");
        String cookie = lastConnection.getRequestProperty("Cookie");
        assertTrue(cookie == null || !cookie.contains("synthetic-session"));
        assertNull(lastConnection.getRequestProperty("X-CSRF-Token"));
    }

    private static final class TestApplication extends AcmApplication {
        final MemoryPreferences preferences = new MemoryPreferences();
        @Override public SharedPreferences getSharedPreferences(String name, int mode) { return preferences; }
    }

    private static final class FakeConnection extends HttpURLConnection {
        private final int code;
        FakeConnection(URL url) { super(url);opens++;if(url.getPath().endsWith("/login"))loginRequests++;code=url.getPath().endsWith("/capabilities")?capabilitiesStatus:url.getPath().endsWith("/me")?meStatus:url.getPath().endsWith("/login")?loginStatus:url.getPath().endsWith("statement.pdf")?pdfStatus:url.getPath().endsWith("/logout")?logoutStatus:readStatus;if(url.getPath().endsWith("/me"))meStatus=200; }
        @Override public void connect() { }
        @Override public void disconnect() { }
        @Override public boolean usingProxy() { return false; }
        @Override public int getResponseCode() { return code; }
        @Override public OutputStream getOutputStream() { return new ByteArrayOutputStream(); }
        @Override public InputStream getInputStream() { return body(); }
        @Override public InputStream getErrorStream() { return body(); }
        @Override public Map<String, List<String>> getHeaderFields() {
            return url.getPath().endsWith("/login") ? Collections.singletonMap("Set-Cookie", Collections.singletonList(
                    "session=synthetic-session; Path=/; Max-Age=3600; Secure; HttpOnly")) : Collections.emptyMap();
        }
        private InputStream body() {
            if(url.getPath().endsWith("statement.pdf"))return new ByteArrayInputStream(pdfBody);
            if(response!=null)return new ByteArrayInputStream(response.apply(url).getBytes(StandardCharsets.UTF_8));
            String value = url.getPath().endsWith("/me")
                    ? "{\"authenticated\":true,\"csrf_token\":\"synthetic-csrf\",\"role\":\"admin\"}" : "{}";
            return new ByteArrayInputStream(value.getBytes(StandardCharsets.UTF_8));
        }
    }

    private static final class MemoryPreferences implements SharedPreferences {
        private final Map<String, Object> values = new HashMap<>();
        @Override public Map<String, ?> getAll() { return new HashMap<>(values); }
        @Override public String getString(String key, String fallback) { return (String) values.getOrDefault(key, fallback); }
        @SuppressWarnings("unchecked") @Override public Set<String> getStringSet(String key, Set<String> fallback) { return (Set<String>) values.getOrDefault(key, fallback); }
        @Override public int getInt(String key, int fallback) { return (int) values.getOrDefault(key, fallback); }
        @Override public long getLong(String key, long fallback) { return (long) values.getOrDefault(key, fallback); }
        @Override public float getFloat(String key, float fallback) { return (float) values.getOrDefault(key, fallback); }
        @Override public boolean getBoolean(String key, boolean fallback) { return (boolean) values.getOrDefault(key, fallback); }
        @Override public boolean contains(String key) { return values.containsKey(key); }
        @Override public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) { }
        @Override public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) { }
        @Override public Editor edit() {
            return new Editor() {
                final Map<String, Object> changes = new HashMap<>();
                final Set<String> removals = new HashSet<>();
                boolean clear;
                private Editor put(String key, Object value) { changes.put(key, value); return this; }
                @Override public Editor putString(String key, String value) { return put(key, value); }
                @Override public Editor putStringSet(String key, Set<String> value) { return put(key, value); }
                @Override public Editor putInt(String key, int value) { return put(key, value); }
                @Override public Editor putLong(String key, long value) { return put(key, value); }
                @Override public Editor putFloat(String key, float value) { return put(key, value); }
                @Override public Editor putBoolean(String key, boolean value) { return put(key, value); }
                @Override public Editor remove(String key) { removals.add(key); return this; }
                @Override public Editor clear() { clear = true; return this; }
                @Override public boolean commit() { apply(); return true; }
                @Override public void apply() {
                    if (clear) values.clear();
                    for (String key : removals) values.remove(key);
                    values.putAll(changes);
                }
            };
        }
    }
}
