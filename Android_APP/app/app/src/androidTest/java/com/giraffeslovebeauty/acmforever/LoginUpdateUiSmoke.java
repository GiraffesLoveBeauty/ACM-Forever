package com.giraffeslovebeauty.acmforever;

import android.app.*;
import android.content.*;
import android.content.pm.PackageInstaller;
import android.os.*;
import android.view.*;
import android.widget.*;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.*;

/** Anonymous recovery with an unavailable business server; no production credentials or writes. */
final class LoginUpdateUiSmoke {
    private final Instrumentation test;
    private final Context context;
    private final List<Activity> opened=new ArrayList<>();
    private final AtomicInteger business=new AtomicInteger(),checks=new AtomicInteger(),fallback=new AtomicInteger();
    private final CountDownLatch loginEntered=new CountDownLatch(1),loginRelease=new CountDownLatch(1);
    private volatile boolean giteeFails=true,allFail,holdLogin;
    private volatile long code;
    private AppUpdates updates;
    private Activity activity;
    private LoginUpdateUiSmoke(Instrumentation test){this.test=test;context=test.getTargetContext();}
    static void run(Instrumentation test){new LoginUpdateUiSmoke(test).run();}
    private void run(){
        Bundle result=new Bundle();int outcome=Activity.RESULT_CANCELED;
        AcmApplication app=(AcmApplication)context.getApplicationContext();ApiClient api=app.api();String base=api.getBaseUrl();AppUpdates old=app.updates();
        SharedPreferences prefs=AppAppearance.prefs(context);Map<String,?> saved=new HashMap<>(prefs.getAll());
        try{
            URL.setURLStreamHandlerFactory(protocol->"https".equals(protocol)?new URLStreamHandler(){protected URLConnection openConnection(URL url){return new Fixture(url);}}:null);
            api.logout();api.setBaseUrl("https://business-down.test.invalid");api.setNetworkAvailable(()->true);
            prefs.edit().putString("api_base_url",api.getBaseUrl()).putBoolean("auto_login",false).remove("app_update_url").remove("app_update_manifest").remove("app_update_source").remove("app_update_download").remove("app_update_verified").commit();
            updates=new AppUpdates(context,api,()->true);field(app,"updates",updates);code=updates.currentVersion()+1;
            activity=open(new Intent(context,MainActivity.class));await(()->has("账号登录"),"login page");check(has("检查更新 / 修复安装"),"login recovery entry");
            Activity login=activity;activity=clickOpen("检查更新 / 修复安装",LoginUpdateActivity.class);
            await(()->has("下载安装包")&&has("新版版本号","9.9.99"),"anonymous offer through GitHub fallback");
            check(!api.isLoggedIn()&&business.get()==0&&fallback.get()>0,"no business session needed");
            main(()->{check(!hasRoot("待发布测试版")&&!hasRoot("设置发布地址")&&!hasRoot("搜索设置"),"recovery has no settings/private navigation");});
            recreate();await(()->has("取消更新"),"offer survives recreation signed out");
            activity=clickOpen("下载安装包",UpdateDownloadActivity.class);await(()->has("正在下载…"),"anonymous download page");
            main(()->check(LoginGate.publicUpdate(activity),"public recovery marker follows download"));
            recreate();await(()->has("安装包下载"),"download page survives recreation");
            main(updates::cancelDownload);await(()->has("下载已取消"),"anonymous cancel");
            activity=open(new Intent(context,LoginUpdateActivity.class));await(()->has("取消更新"),"reopen recovery");click("取消更新");
            code=updates.currentVersion();giteeFails=false;click("检查更新");await(()->has("已是最新版本"),"latest confirmation signed out");click("确认");
            allFail=true;click("检查更新");await(()->state(()->!updates.busy()),"failed check returns");check(!updates.error().isEmpty(),"failed sources visible");
            allFail=false;click("检查更新");await(()->has("已是最新版本"),"retry succeeds");click("确认");
            main(()->updates.source("https://broken-source.test.invalid/update.json"));click("检查更新");await(()->state(()->!updates.busy()),"custom source failure");check(!updates.error().isEmpty(),"broken custom source reported");
            click("恢复默认更新源");await(()->has("已是最新版本"),"restore default from recovery");click("确认");check(updates.endpoint().equals(UpdateSources.GITEE_LATEST),"Gitee default restored");
            // Exercise the same PackageInstaller callback continuation used with installed native splits.
            String action=context.getPackageName()+".test.RECOVERY_CONFIRM";
            Instrumentation.ActivityMonitor confirmation=test.addMonitor(new IntentFilter(action),null,true);
            try{updates.installerResult("app-update",PackageInstaller.STATUS_PENDING_USER_ACTION,"",new Intent(action));await(()->confirmation.getHits()==1,"signed-out system confirmation");updates.installerResult("app-update",PackageInstaller.STATUS_FAILURE_ABORTED,"",null);test.waitForIdleSync();}finally{test.removeMonitor(confirmation);}
            int before=checks.get();
            for(Intent forbidden:Arrays.asList(new Intent(context,UpdateActivity.class),new Intent(context,UpdateActivity.class).putExtra("admin_distribution",true),new Intent(context,LoginUpdateActivity.class).putExtra("admin_distribution",true),new Intent(context,UpdateDownloadActivity.class).putExtra("login_update_recovery",true).putExtra("admin_distribution",true))){
                Instrumentation.ActivityMonitor gate=test.addMonitor(MainActivity.class.getName(),null,false);
                try{Activity from=activity;main(()->from.startActivity(forbidden));Activity redirected=test.waitForMonitorWithTimeout(gate,10000);check(redirected!=null,"private/business page redirected");activity=redirected;opened.add(redirected);await(()->has("账号登录"),"login after blocked page");}finally{test.removeMonitor(gate);}
            }
            check(checks.get()==before&&business.get()==0,"blocked update intents start no public/private API requests: checks="+checks.get()+" expected="+before+" business="+business.get());
            // Keep a real login request stalled while the separate public updater completes.
            holdLogin=true;main(()->{List<EditText> inputs=new ArrayList<>();collect(activity.getWindow().getDecorView(),inputs);check(inputs.size()>=2,"login fields");inputs.get(0).setText("90000001");inputs.get(1).setText("Synthetic-Test!");});click("登录");check(loginEntered.await(8,TimeUnit.SECONDS),"business login pending");
            await(()->has("正在登录…"),"login waiting");activity=clickOpen("检查更新 / 修复安装",LoginUpdateActivity.class);await(()->has("已是最新版本"),"recovery completes while business login blocked");check(!api.isLoggedIn(),"recovery never authenticates");click("确认");loginRelease.countDown();
            result.putString("stream","PASS: signed-out entry; Gitee failure/GitHub fallback; offer and download recreation; system download/cancel; latest confirmation; retry and broken-source reset; pending PackageInstaller confirmation without login; private/admin/business gates; slow login cannot block recovery. No production requests.\n");result.putBoolean("passed",true);outcome=Activity.RESULT_OK;
        }catch(Throwable failure){result.putString("stream","FAIL: "+android.util.Log.getStackTraceString(failure));}
        finally{
            loginRelease.countDown();if(updates!=null)main(updates::cancelDownload);for(Activity page:opened)main(()->{if(!page.isDestroyed()){ModalDialogs.close(page);page.finish();}});
            try{api.logout();}catch(Exception ignored){}api.setBaseUrl(base);try{field(app,"updates",old);}catch(Exception ignored){}
            SharedPreferences.Editor edit=prefs.edit().clear();for(Map.Entry<String,?> item:saved.entrySet()){Object v=item.getValue();String k=item.getKey();if(v instanceof String)edit.putString(k,(String)v);else if(v instanceof Boolean)edit.putBoolean(k,(Boolean)v);else if(v instanceof Integer)edit.putInt(k,(Integer)v);else if(v instanceof Long)edit.putLong(k,(Long)v);else if(v instanceof Float)edit.putFloat(k,(Float)v);else if(v instanceof Set)edit.putStringSet(k,new HashSet<>((Set<String>)v));}edit.commit();
        }
        test.finish(outcome,result);
    }
    private Activity open(Intent intent){Activity page=test.startActivitySync(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));opened.add(page);return page;}
    private Activity clickOpen(String label,Class<?> type){Instrumentation.ActivityMonitor monitor=test.addMonitor(type.getName(),null,false);try{click(label);Activity page=test.waitForMonitorWithTimeout(monitor,10000);check(page!=null,"opened "+type.getSimpleName());opened.add(page);return page;}finally{test.removeMonitor(monitor);}}
    private void recreate(){Activity old=activity;Instrumentation.ActivityMonitor monitor=test.addMonitor(old.getClass().getName(),null,false);try{main(old::recreate);activity=test.waitForMonitorWithTimeout(monitor,10000);check(activity!=null&&activity!=old,"recreated page");opened.add(activity);}finally{test.removeMonitor(monitor);}}
    private void main(Runnable work){test.runOnMainSync(work);}
    private static void field(Object owner,String name,Object value)throws Exception{java.lang.reflect.Field f=owner.getClass().getDeclaredField(name);f.setAccessible(true);f.set(owner,value);}
    private boolean state(BooleanSupplier check){boolean[] value={false};main(()->value[0]=check.getAsBoolean());return value[0];}
    private View walk(View view,Predicate<View> predicate){if(predicate.test(view))return view;if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){View found=walk(((ViewGroup)view).getChildAt(i),predicate);if(found!=null)return found;}return null;}
    private void collect(View v,List<EditText> inputs){if(v instanceof EditText&&v.isShown())inputs.add((EditText)v);if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++)collect(((ViewGroup)v).getChildAt(i),inputs);}
    private View decor(){try{java.lang.reflect.Field f=ModalDialogs.class.getDeclaredField("visible");f.setAccessible(true);java.lang.ref.WeakReference<?> ref=(java.lang.ref.WeakReference<?>)((Map<?,?>)f.get(null)).get(activity);AlertDialog dialog=ref==null?null:(AlertDialog)ref.get();if(dialog!=null&&dialog.isShowing())return dialog.getWindow().getDecorView();}catch(Exception e){throw new AssertionError(e);}return activity.getWindow().getDecorView();}
    private View find(String text){return walk(decor(),v->v instanceof TextView&&text.contentEquals(((TextView)v).getText()));}
    private boolean has(String text){return state(()->find(text)!=null);}
    private boolean has(String description,String value){return state(()->walk(decor(),v->(description+" "+value).equals(v.getContentDescription()))!=null);}
    private boolean hasRoot(String text){return walk(activity.getWindow().getDecorView(),v->v instanceof TextView&&text.contentEquals(((TextView)v).getText()))!=null;}
    private void click(String text){main(()->{View found=find(text);check(found!=null&&found.isEnabled(),"clickable: "+text);found.performClick();});test.waitForIdleSync();}
    private void await(BooleanSupplier condition,String name)throws Exception{long end=SystemClock.uptimeMillis()+15000;while(SystemClock.uptimeMillis()<end){if(condition.getAsBoolean())return;Thread.sleep(60);}throw new AssertionError("Timeout: "+name);}
    private static void check(boolean value,String label){if(!value)throw new AssertionError(label);}
    private final class Fixture extends HttpURLConnection {
        Fixture(URL url){super(url);}public void connect(){}public void disconnect(){}public boolean usingProxy(){return false;}public OutputStream getOutputStream(){return new ByteArrayOutputStream();}
        public int getResponseCode()throws IOException{
            String address=url.toString();
            if(url.getHost().equals("business-down.test.invalid")){business.incrementAndGet();if(holdLogin){loginEntered.countDown();try{if(!loginRelease.await(60,TimeUnit.SECONDS))throw new IOException("held business timed out");}catch(InterruptedException e){Thread.currentThread().interrupt();throw new IOException(e);}}throw new IOException("business unavailable");}
            check(getRequestProperty("Cookie")==null&&getRequestProperty("Authorization")==null,"no public credentials");
            if(url.getHost().equals("broken-source.test.invalid"))throw new IOException("broken custom source");
            if(address.equals(UpdateSources.GITEE_LATEST)){checks.incrementAndGet();if(giteeFails||allFail)throw new IOException("Gitee unavailable");return 200;}
            if(address.equals(UpdateSources.GITHUB_LATEST)){fallback.incrementAndGet();if(allFail)throw new IOException("GitHub unavailable");return 200;}
            if(url.getHost().equals("gitee.com")&&url.getPath().endsWith("update.json"))return 200;
            throw new IOException("External traffic forbidden: "+url.getHost());
        }
        public InputStream getInputStream()throws IOException{
            try{JSONObject body=new JSONObject();if(url.toString().equals(UpdateSources.GITEE_LATEST))body.put("tag_name","v9.9.99").put("prerelease",false);
                else {boolean primary=url.getHost().equals("gitee.com");body.put("packageName",context.getPackageName()).put("versionCode",code).put("versionName","9.9.99").put("schemaVersion",2).put("distribution","release").put("apkUrl",primary?UpdateSources.asset("9.9.99","acmforever-9.9.99.apk",true):"https://downloads.invalid/recovery.apk").put("sha256",String.join("",Collections.nCopies(64,"a"))).put("sizeBytes",2048).put("minSdk",26).put("notes","Synthetic formal repair release").put("modulesUrl",primary?UpdateSources.asset("9.9.99","modules.json",true):"");}
                return new ByteArrayInputStream(body.toString().getBytes(StandardCharsets.UTF_8));
            }catch(Exception e){throw new IOException(e);}
        }
    }
}
