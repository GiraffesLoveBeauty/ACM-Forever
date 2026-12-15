package com.giraffeslovebeauty.acmforever;

import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.database.Cursor;
import android.net.*;
import android.os.*;
import android.provider.Settings;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.widget.*;
import org.json.JSONObject;
import java.io.*;
import java.lang.ref.WeakReference;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;

/** Process-owned update state; system downloads survive page changes and process restarts. */
final class AppUpdates {
    private final String KEY;
    private final boolean administrator;
    private final AppDistribution installed;
    private long adminOwner=-1;
    private String previewInstallReceipt="preview-app-update:"+UUID.randomUUID();
    private volatile long privateTicket;
    private boolean privateDownloading,installAuthorizing;
    private final Context context;
    private final ApiClient api;
    private final SharedPreferences prefs;
    private final java.util.function.BooleanSupplier network;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private final ExecutorService moduleIo=Executors.newSingleThreadExecutor();
    private WeakReference<Activity> owner=new WeakReference<>(null);
    private Runnable listener;
    private UpdateManifest release;
    private String source="",error="",verifiedName="",pendingResult="",downloadState="";
    private long downloadId=-1;private volatile long generation;
    private String checkedModules="尚未检查模块更新";
    private long moduleCheckGeneration;
    String modulesStatus(){return checkedModules;}
    private String moduleStatus="";private Intent moduleInstallConfirmation;
    private boolean checking,verifying,installRequested,clearingPackages,noPreview;
    private int progress=-1,downloadAttempt;
    private String checkedSource="";
    private String sourceDiagnostics="";
    private long promptedVersion;
    private boolean pendingOffer,openingDownload,openingInstaller;
    private volatile boolean awaitingModuleInstall;
    boolean awaitingModuleInstall(){return awaitingModuleInstall;}
    private AlertDialog offerDialog;
    private final Runnable presentOffer=this::presentOffer;
    private final Runnable poll=this::pollDownload;

    AppUpdates(Context context,ApiClient api){
        this(context,api,()->networkAvailable(context));
    }
    AppUpdates(Context context,ApiClient api,java.util.function.BooleanSupplier network){
        this(context,api,network,false);
    }
    AppUpdates(Context context,ApiClient api,java.util.function.BooleanSupplier network,boolean administrator){
        this.context=context.getApplicationContext();this.api=api;prefs=AppAppearance.prefs(context);
        this.administrator=administrator;installed=AppDistribution.installed(context);KEY=administrator?"preview_update_":"app_update_";
        this.network=java.util.Objects.requireNonNull(network);
        if(administrator){clearStored();return;} // Private downloads never survive account/process changes.
        prefs.edit().remove(KEY+"wifi_download").apply();
        downloadId=prefs.getLong(KEY+"download",-1);verifiedName=prefs.getString(KEY+"verified","");downloadAttempt=prefs.getInt(KEY+"download_attempt",0);checkedSource=prefs.getString(KEY+"checked_source","");sourceDiagnostics=prefs.getString(KEY+"source_diagnostics","");
        try{
            source=endpoint();
            if(source.equals(prefs.getString(KEY+"source",""))){
                String stored=prefs.getString(KEY+"manifest","");
                if(!stored.isEmpty()){release=new UpdateManifest(new JSONObject(stored),context.getPackageName());release.requireChannel(channel());}
                if(release!=null&&candidateAllowed(release)){
                    downloadId=prefs.getLong(KEY+"download",-1);verifiedName=prefs.getString(KEY+"verified","");
                    if(!verifiedFile().isFile())verifiedName="";
                }else clearStored();
            }else clearStored();
        }catch(Exception ignored){clearStored();}
    }
    boolean administrator(){return administrator;}
    String installReceipt(){return administrator?previewInstallReceipt:"app-update";}
    boolean ownsInstallReceipt(String receipt){return installReceipt().equals(receipt);}
    boolean canOpenPrivateApk(String name){return administrator&&ready()&&name.equals(verifiedName);}
    boolean previewInstalled(){return installed.preview;}
    int installedPreviewRevision(){return installed.revision;}
    private String targetPackage(){return context.getPackageName();}
    private boolean candidateAllowed(UpdateManifest candidate){return candidate.installable(currentVersion(),installed.preview,installed.revision,installed.releaseCode,administrator);}
    private boolean otherBusy(){return context instanceof AcmApplication&&((AcmApplication)context).otherUpdatesBusy(this);}
    void sessionChanged(){ui.post(()->{
        if(administrator&&(adminOwner!=api.sessionGeneration()||!api.isAdministrator())){
            cancelDownload();checking=false;installAuthorizing=false;adminOwner=api.sessionGeneration();release=null;deleteVerified();pendingOffer=false;pendingResult="";
            previewInstallReceipt="preview-app-update:"+UUID.randomUUID();moduleInstallConfirmation=null;awaitingModuleInstall=false;openingInstaller=false;installRequested=false;
            if(offerDialog!=null){offerDialog.setOnDismissListener(null);offerDialog.dismiss();offerDialog=null;}save();changed();
        }
    });}
    void attach(Activity activity,Runnable changed){owner=new WeakReference<>(activity);listener=changed;openingDownload=false;openingInstaller=false;syncSource();changed();ui.removeCallbacks(presentOffer);ui.post(presentOffer);if(downloadId!=-1&&!verifying){ui.removeCallbacks(poll);ui.post(poll);}}
    void detach(Activity activity){if(owner.get()==activity){
        ui.removeCallbacks(presentOffer);
        // A rotation/background transition is not a decision to cancel the update.
        if(offerDialog!=null){offerDialog.setOnDismissListener(null);offerDialog.dismiss();offerDialog=null;}
        owner.clear();listener=null;
    }}
    private Activity activity(){Activity a=owner.get();return a==null||a.isFinishing()||a.isDestroyed()?null:a;}
    boolean operationActive(){return busy()||openingInstaller||awaitingModuleInstall;}
    boolean automatic(){return !administrator&&!installed.preview&&prefs.getBoolean(KEY+"automatic",true);}
    void automatic(boolean value){if(!administrator&&!installed.preview)prefs.edit().putBoolean(KEY+"automatic",value).apply();changed();}
    void maybeCheck(){if(api.isLoggedIn()&&automatic()&&!busy())check(false);}
    void startupCheck(){if(api.isLoggedIn())maybeCheck();}
    long currentVersion(){try{PackageInfo p=context.getPackageManager().getPackageInfo(context.getPackageName(),0);return Build.VERSION.SDK_INT>=28?p.getLongVersionCode():p.versionCode;}catch(Exception e){return 0;}}
    String currentName(){try{return context.getPackageManager().getPackageInfo(context.getPackageName(),0).versionName;}catch(Exception e){return "未知";}}
    String installedTargetName(){try{return context.getPackageManager().getPackageInfo(targetPackage(),0).versionName;}catch(Exception e){return "尚未安装";}}
    private String channel(){return administrator?"preview":"release";}
    String endpoint(){
        if(administrator)return api.getBaseUrl()+"/api/admin/android/releases/latest";
        String configured=prefs.getString(KEY+"url","");
        if(configured.trim().isEmpty())configured=context.getString(R.string.default_update_manifest_url);
        return UpdateManifest.https(configured);
    }
    void source(String value){
        if(administrator)throw new IllegalArgumentException("测试版只使用当前服务器的管理员鉴权下载接口。");
        if(busy())throw new IllegalArgumentException("请等待当前检查完成，或先取消下载。");
        String checked=value.trim().isEmpty()?"":UpdateManifest.https(value);
        prefs.edit().putString(KEY+"url",checked).apply();syncSource();changed();
    }
    String customSource(){return prefs.getString(KEY+"url","");}
    private boolean syncSource(){
        String next;try{next=endpoint();}catch(Exception e){error=e.getMessage();return false;}
        if(next.equals(source))return true;
        if(offerDialog!=null){offerDialog.setOnDismissListener(null);offerDialog.dismiss();offerDialog=null;}
        ++generation;cancelDownload();source=next;release=null;error="";checking=false;pendingOffer=false;pendingResult="";promptedVersion=0;clearStored();
        prefs.edit().remove(KEY+"checked_build").apply();
        return true;
    }
    boolean busy(){return checking||verifying||clearingPackages||downloadId!=-1||privateDownloading||installAuthorizing;}
    boolean checking(){return checking;}
    boolean downloading(){return downloadId!=-1||privateDownloading;}
    boolean verifying(){return verifying;}
    int progress(){return progress;}
    boolean ready(){return (!administrator||api.isAdministrator()&&adminOwner==api.sessionGeneration())&&!verifiedName.isEmpty()&&verifiedFile().isFile();}
    boolean available(){return release!=null&&candidateAllowed(release)&&release.minSdk<=Build.VERSION.SDK_INT;}
    String error(){return error;}
    String lastCheck(){long time=prefs.getLong(KEY+"attempt",0),success=prefs.getLong(KEY+"success",0);if(time==0)return "尚未发起检查";String label=new java.text.SimpleDateFormat("MM-dd HH:mm",Locale.CHINA).format(new Date(time));return "最近检查："+label+(checking?" · 检查中":success>=time?" · 成功":" · 未完成或失败，可立即手动重试");}
    String status(){
        if(awaitingModuleInstall)return "等待系统安装确认…";
        if(clearingPackages)return "正在清理已下载安装包…";
        if(checking)return "正在检查新版本…";
        if(verifying)return moduleStatus.isEmpty()?"正在校验安装包…":moduleStatus;
        if(downloading())return !downloadState.isEmpty()?downloadState:progress<0?"正在等待或下载安装包…":"正在下载安装包 · "+progress+"%";
        if(ready())return "新版已下载，等待安装";
        if(!error.isEmpty())return error;
        if(release==null)return noPreview?"暂无待发布测试版":"尚未检查更新";
        if(!candidateAllowed(release))return "已是最新版";
        if(release.minSdk>Build.VERSION.SDK_INT)return "新版本需要 Android API "+release.minSdk+" 或更高版本";
        return administrator?"发现待发布测试版 "+release.versionName+" · 测试"+release.previewRevision:installed.preview?"可切换至正式版 "+release.versionName:"发现新版本 "+release.versionName;
    }
    String notes(){return release==null?"":release.notes;}
    String downloadLabel(){return release==null?"下载新版安装包":administrator?"安装测试版 "+release.versionName+" · 测试"+release.previewRevision:installed.preview?"切换正式版 "+release.versionName:"更新 "+release.versionName+" 版本";}
    void dismissError(){error="";changed();}
    private void changed(){if(listener!=null&&activity()!=null)listener.run();}
    void check(boolean manual){
        if(!syncSource()){changed();return;}if(busy()||otherBusy())return;
        long now=System.currentTimeMillis();
        if(!manual){
            java.time.ZoneId zone=java.time.ZoneId.systemDefault();
            if(!api.isLoggedIn()||!automatic()||!UpdateCheckDay.due(now,prefs.getLong(KEY+"success",0),zone)||!UpdateCheckDay.due(now,prefs.getLong(KEY+"auto_attempt",0),zone))return;
            // Persist before dispatch, so rotations/restarts and failures cannot repeat today's automatic attempt.
            if(!prefs.edit().putLong(KEY+"auto_attempt",now).commit())return;
        }
        error="";sourceDiagnostics="";pendingResult="";checking=true;noPreview=false;if(administrator)adminOwner=api.sessionGeneration();changed();
        final long ticket=++generation;final String address=source;++moduleCheckGeneration;
        prefs.edit().putLong(KEY+"attempt",System.currentTimeMillis()).apply();
        io.execute(()->{
            try{
                if(address.isEmpty())throw new ApiClient.UnconfiguredException();
                if(!network.getAsBoolean())throw new ApiClient.NoNetworkException();
                final UpdateSources.Checked selected;
                UpdateManifest found;
                if(administrator){
                    selected=null;
                    JSONObject metadata=api.adminRelease();
                    if(!metadata.optBoolean("available",true)){
                        ui.post(()->{if(ticket!=generation)return;checking=false;if(adminOwner!=api.sessionGeneration()||!api.isAdministrator()){sessionChanged();return;}release=null;deleteVerified();noPreview=true;pendingOffer=false;pendingResult=manual?"暂无待发布测试版":"";prefs.edit().putLong(KEY+"success",System.currentTimeMillis()).putLong(KEY+"checked_build",currentVersion()).apply();save();changed();presentOffer();});return;
                    }
                    found=UpdateManifest.administrator(metadata,api.getBaseUrl());found.requireChannel(channel());
                }
                else {
                    selected=UpdateSources.check(address,context.getPackageName(),channel(),currentVersion(),this::readManifest);
                    found=selected.manifest;
                }
                ui.post(()->{
                    if(ticket!=generation)return;checking=false;checkedModules="正在单独检查已下载模块…";checkedSource=selected==null?address:selected.endpoint;sourceDiagnostics=selected==null?"":selected.diagnostics;
                    if(administrator&&(adminOwner!=api.sessionGeneration()||!api.isAdministrator())){sessionChanged();return;}
                    if(release==null||release.versionCode!=found.versionCode||!release.sha256.equals(found.sha256)){deleteVerified();}
                    release=found;prefs.edit().putLong(KEY+"success",System.currentTimeMillis()).putLong(KEY+"checked_build",currentVersion()).apply();save();changed();
                    if((manual||automatic())&&available()&&!ready()&&(manual||promptedVersion!=found.versionCode)){
                        pendingOffer=true;presentOffer();
                    }else if(manual){
                        pendingResult=!candidateAllowed(found)?"已是最新版本":ready()?"新版已下载，请点击安装新版继续":status();presentOffer();
                    }
                    checkModules(found);
                });
            }catch(Exception failure){ui.post(()->{if(ticket!=generation)return;checking=false;error=failure instanceof IllegalArgumentException||failure instanceof UpdateSources.Unavailable?failure.getMessage():FailureState.title(failure);changed();});}
        });
    }
    private void checkModules(UpdateManifest found){long moduleTicket=moduleCheckGeneration;moduleIo.execute(()->{
        String report="尚未下载可选模块";
        try{if(found.modulesEmbedded)report="完整离线 APK 已包含四个模块；安装时只衔接已启用模块，无需单独下载。";else if(!ModuleStore.acquired(context).isEmpty())report=found.modulesUrl.isEmpty()?"此版本未提供模块更新清单；旧文件与设置会保留":ModuleUpdates.summary(context,found);}
        catch(Exception failure){report="模块检查失败："+failure.getMessage();}
        String value=report;ui.post(()->{if(moduleTicket!=moduleCheckGeneration||release!=found)return;checkedModules=value;changed();});
    });}
    String sourceStatus(){if(administrator)return endpoint()+"\n仅管理员鉴权，手动选择待发布测试版";return endpoint()+(UpdateSources.GITEE_LATEST.equals(endpoint())?"\n优先 Gitee，不可用时尝试 GitHub":"\n正在使用自定义地址；清空地址可恢复 Gitee 优先")+(checkedSource.isEmpty()?"":"\n最近成功来源："+UpdateSources.label(checkedSource))+(sourceDiagnostics.isEmpty()?"":"\n更新源诊断：\n"+sourceDiagnostics);}
    private JSONObject readManifest(String address,int limit)throws Exception{
        HttpURLConnection connection=openManifest(address);
        try(InputStream stream=connection.getInputStream();ByteArrayOutputStream bytes=new ByteArrayOutputStream()){
            byte[] buffer=new byte[4096];int n;
            while((n=stream.read(buffer))!=-1){if(bytes.size()+n>limit)throw new IllegalArgumentException("版本清单超过大小限制。");bytes.write(buffer,0,n);}
            return new JSONObject(new String(bytes.toByteArray(),StandardCharsets.UTF_8));
        }finally{connection.disconnect();}
    }
    private HttpURLConnection openManifest(String address)throws Exception{
        String next=UpdateManifest.https(address);
        for(int hop=0;hop<=5;hop++){
            HttpURLConnection connection=(HttpURLConnection)new URL(next).openConnection();
            boolean keep=false;
            try{
                connection.setConnectTimeout(10000);connection.setReadTimeout(10000);connection.setUseCaches(false);connection.setInstanceFollowRedirects(false);connection.setRequestProperty("User-Agent","ACMForever-Updates/2");connection.setRequestProperty("Accept","application/json");
                int status=connection.getResponseCode();
                if(status==200){keep=true;return connection;}
                if(status==301||status==302||status==303||status==307||status==308){
                    if(hop==5)throw new IllegalArgumentException("更新清单重定向次数过多。");
                    next=UpdateManifest.redirected(next,connection.getHeaderField("Location"));
                }else throw new ApiClient.ApiException(status,"版本发布接口 HTTP "+status,false);
            }finally{if(!keep)connection.disconnect();}
        }
        throw new IllegalArgumentException("更新清单重定向次数过多。");
    }
    private void presentOffer(){
        Activity a=activity();if(a==null||!canPresent(a)||busy()||offerDialog!=null)return;
        if(!pendingOffer&&pendingResult.isEmpty())return;
        if(ModalDialogs.isShowing(a)){ui.removeCallbacks(presentOffer);ui.postDelayed(presentOffer,500);return;}
        if(!pendingResult.isEmpty()){
            AlertDialog dialog=new ModalDialogs.Builder(a).setTitle(pendingResult).setPositiveButton("确认",(d,w)->{}).create();offerDialog=dialog;
            dialog.setOnDismissListener(d->{offerDialog=null;pendingResult="";});ModalDialogs.show(dialog);return;
        }
        if(!available()||ready()){pendingOffer=false;return;}
        LinearLayout panel=new LinearLayout(a);panel.setOrientation(LinearLayout.VERTICAL);
        TextView version=new TextView(a);version.setText("ACMforever "+release.versionName+(administrator?" · 测试"+release.previewRevision:""));version.setContentDescription("新版版本号 "+release.versionName);version.setTextColor(MobileStyle.TEXT);version.setTextSize(23);version.setTypeface(null,android.graphics.Typeface.BOLD);version.setGravity(android.view.Gravity.CENTER);version.setPadding(0,0,0,MobileStyle.dp(a,16));panel.addView(version,new LinearLayout.LayoutParams(-1,-2));
        TextView heading=new TextView(a);heading.setText("更新说明");heading.setTextColor(MobileStyle.MUTED);heading.setTextSize(13);heading.setPadding(0,0,0,MobileStyle.dp(a,8));panel.addView(heading);
        ScrollView description=new ScrollView(a){@Override protected void onMeasure(int width,int height){int limit=(int)(getResources().getDisplayMetrics().heightPixels*.24f);super.onMeasure(width,android.view.View.MeasureSpec.makeMeasureSpec(limit,android.view.View.MeasureSpec.AT_MOST));}};
        TextView copy=new TextView(a);copy.setText(notes().isEmpty()?"此版本未提供更新说明。":notes());copy.setContentDescription("新版更新说明");copy.setTextColor(MobileStyle.TEXT);copy.setTextSize(15);copy.setLineSpacing(MobileStyle.dp(a,4),1);copy.setPadding(0,0,0,MobileStyle.dp(a,16));description.addView(copy);panel.addView(description,new LinearLayout.LayoutParams(-1,-2));
        LinearLayout actions=new LinearLayout(a);
        Button download=new Button(a);download.setText("下载安装包");MobileStyle.button(download,true);
        Button cancel=new Button(a);cancel.setText("取消更新");MobileStyle.button(cancel,false);
        GradientDrawable red=new GradientDrawable();red.setColor(0x80ff0000);red.setCornerRadius(MobileStyle.dp(a,12));cancel.setBackground(red);
        cancel.setTextColor(ThemePalette.readable(new int[]{ThemePalette.mix(MobileStyle.PANEL,Color.RED,.5)},MobileStyle.TEXT,4.5));
        LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(0,MobileStyle.dp(a,56),1);left.setMarginEnd(MobileStyle.dp(a,6));actions.addView(download,left);
        LinearLayout.LayoutParams right=new LinearLayout.LayoutParams(0,MobileStyle.dp(a,56),1);right.setMarginStart(MobileStyle.dp(a,6));actions.addView(cancel,right);LinearLayout.LayoutParams actionBounds=new LinearLayout.LayoutParams(-1,-2);actionBounds.topMargin=MobileStyle.dp(a,16);panel.addView(actions,actionBounds);
        AlertDialog dialog=new ModalDialogs.Builder(a).setTitle(administrator?"待发布测试版":installed.preview?"切回正式版":"发现新版本").setView(panel).create();offerDialog=dialog;
        final long offeredVersion=release.versionCode;
        dialog.setOnDismissListener(d->{offerDialog=null;pendingOffer=false;promptedVersion=offeredVersion;});
        cancel.setOnClickListener(v->dialog.dismiss());
        download.setOnClickListener(v->{download.setEnabled(false);dialog.dismiss();openDownload(a);});ModalDialogs.show(dialog);
    }
    void openDownload(Activity a){
        if(openingDownload||a.isFinishing()||a.isDestroyed()||!canPresent(a))return;
        if(!ready()&&!busy())download();
        if(!downloading()&&!verifying()&&!ready()&&error.isEmpty())return;
        openingDownload=true;
        try{a.startActivity(new Intent(a,UpdateDownloadActivity.class).putExtra("admin_distribution",administrator).putExtra("login_update_recovery",!administrator&&LoginGate.publicUpdate(a)));}catch(Exception e){openingDownload=false;fail(e);}
    }
    private boolean canPresent(Activity a){return api.isLoggedIn()||!administrator&&LoginGate.publicUpdate(a);}
    void download(){
        if(!syncSource()){changed();return;}if(busy()||otherBusy()||!available()||ready())return;
        if(administrator){downloadPrivate();return;}
        downloadAttempt=0;enqueueDownload();
    }
    private void enqueueDownload(){
        try{
            DownloadManager.Request request=new DownloadManager.Request(Uri.parse(release.downloadUrls().get(downloadAttempt)));
            request.setTitle("ACMforever "+release.versionName);request.setDescription("下载后校验并由系统确认安装");
            request.setMimeType("application/vnd.android.package-archive");request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            request.setDestinationInExternalFilesDir(context,Environment.DIRECTORY_DOWNLOADS,"acmforever-"+release.versionCode+"-"+System.currentTimeMillis()+".apk");
            downloadId=downloads().enqueue(request);progress=-1;downloadState=downloadAttempt==0?"正在等待下载…":"Gitee 下载失败，正在改用 GitHub…";error="";save();changed();ui.removeCallbacks(poll);ui.postDelayed(poll,1000);
        }catch(Exception e){downloadId=-1;fail(e);}
    }
    private void downloadPrivate(){
        if(!api.isAdministrator()||adminOwner!=api.sessionGeneration()){fail(new IllegalArgumentException("请重新确认管理权限。"));return;}
        final long ticket=++privateTicket,owner=adminOwner;final UpdateManifest expected=release;
        privateDownloading=true;progress=-1;error="";changed();
        io.execute(()->{
            File file=null;
            try{
                api.refreshSession();if(owner!=api.sessionGeneration()||!api.isAdministrator())throw new IllegalArgumentException("管理权限已失效。");
                File folder=new File(context.getCacheDir(),"updates");if(!folder.isDirectory()&&!folder.mkdirs())throw new IOException("无法创建更新缓存。");
                file=File.createTempFile("verified-preview-",".apk",folder);
                api.adminApk(owner,expected.previewTag,file,()->ticket!=privateTicket,bytes->ui.post(()->{if(ticket==privateTicket){int next=(int)Math.min(100,bytes*100/expected.sizeBytes);if(next!=progress){progress=next;changed();}}}));
                if(ticket!=privateTicket)throw new IOException("下载已取消");
                MessageDigest digest=MessageDigest.getInstance("SHA-256");try(InputStream in=new FileInputStream(file)){byte[] buffer=new byte[16384];int n;while((n=in.read(buffer))!=-1)digest.update(buffer,0,n);}
                StringBuilder hash=new StringBuilder();for(byte b:digest.digest())hash.append(String.format(Locale.ROOT,"%02x",b&255));
                if(!expected.sha256.equals(hash.toString())||file.length()!=expected.sizeBytes)throw new IllegalArgumentException("安装包校验失败。");
                validatePackage(file,expected);final File verified=file;
                ui.post(()->{if(ticket!=privateTicket||owner!=api.sessionGeneration()||!api.isAdministrator()){verified.delete();return;}privateDownloading=false;verifiedName=verified.getName();save();changed();});
            }catch(Exception e){if(file!=null)file.delete();ui.post(()->{if(ticket!=privateTicket)return;privateDownloading=false;fail(e);});}
        });
    }
    private DownloadManager downloads(){return (DownloadManager)context.getSystemService(Context.DOWNLOAD_SERVICE);}
    private void pollDownload(){
        if(downloadId==-1||verifying||release==null)return;
        try(Cursor cursor=downloads().query(new DownloadManager.Query().setFilterById(downloadId))){
            if(cursor==null||!cursor.moveToFirst())throw new IllegalArgumentException("下载任务不存在，请重新下载。");
            long total=cursor.getLong(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)),bytes=cursor.getLong(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR));
            if(total>UpdateManifest.MAX_APK_BYTES||bytes>UpdateManifest.MAX_APK_BYTES)throw new IllegalArgumentException("安装包超过大小限制。");
            progress=total>0?(int)Math.min(100,bytes*100/total):-1;
            int status=cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS));
            int reason=cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON));
            downloadState=status==DownloadManager.STATUS_PENDING?"正在等待下载…":status==DownloadManager.STATUS_PAUSED?(reason==DownloadManager.PAUSED_WAITING_FOR_NETWORK?"无网络，恢复连接后继续下载…":reason==DownloadManager.PAUSED_QUEUED_FOR_WIFI?"系统正在等待可用网络…":"连接中断，系统正在重试下载…"):"";changed();
            if(status==DownloadManager.STATUS_FAILED){
                if(UpdateSources.retryDownload(reason,downloadAttempt,release.downloadUrls().size())){downloads().remove(downloadId);downloadId=-1;downloadAttempt++;enqueueDownload();return;}
                throw new IllegalArgumentException(reason==DownloadManager.ERROR_INSUFFICIENT_SPACE?"下载失败：存储空间不足。":reason==DownloadManager.ERROR_DEVICE_NOT_FOUND?"下载失败：存储设备不可用。":reason==DownloadManager.ERROR_CANNOT_RESUME?"下载中断且无法续传，请重试。":"安装包下载失败，系统原因 "+reason+"，请重试。");
            }
            if(status==DownloadManager.STATUS_SUCCESSFUL){Uri uri=downloads().getUriForDownloadedFile(downloadId);if(uri==null)throw new IOException("找不到下载文件。");verify(uri);}
            else ui.postDelayed(poll,1000);
        }catch(Exception e){cancelDownload();fail(e);}
    }
    private void verify(Uri uri){
        verifying=true;changed();final UpdateManifest expected=release;final long ticket=generation,task=downloadId;
        io.execute(()->{
            File file=null;
            try{
                File folder=new File(context.getCacheDir(),"updates");if(!folder.isDirectory()&&!folder.mkdirs())throw new IOException("无法创建更新缓存。");
                file=File.createTempFile("verified-",".apk",folder);MessageDigest digest=MessageDigest.getInstance("SHA-256");long bytes=0;
                try(InputStream in=context.getContentResolver().openInputStream(uri);FileOutputStream out=new FileOutputStream(file)){
                    if(in==null)throw new IOException("无法读取安装包。");byte[] buffer=new byte[16384];int n;
                    while((n=in.read(buffer))!=-1){bytes+=n;if(bytes>UpdateManifest.MAX_APK_BYTES)throw new IllegalArgumentException("安装包超过大小限制。");digest.update(buffer,0,n);out.write(buffer,0,n);}
                }
                StringBuilder hash=new StringBuilder();for(byte b:digest.digest())hash.append(String.format(Locale.ROOT,"%02x",b&255));
                if(!expected.sha256.equals(hash.toString())||(expected.sizeBytes>0&&expected.sizeBytes!=bytes))throw new IllegalArgumentException("安装包校验失败，请重新下载。");
                validatePackage(file,expected);final File verified=file;
                ui.post(()->{
                    if(ticket!=generation){verified.delete();return;}
                    if(task!=-1)downloads().remove(task);downloadId=-1;verifying=false;verifiedName=verified.getName();error="";save();changed();
                });
            }catch(Exception e){if(file!=null)file.delete();ui.post(()->{if(ticket!=generation)return;verifying=false;cancelDownload();fail(e);});}
        });
    }
    void validatePackage(File file,UpdateManifest expected)throws Exception{
        PackageManager pm=context.getPackageManager();int flags=PackageManager.GET_META_DATA|(Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES:PackageManager.GET_SIGNATURES);
        PackageInfo next=pm.getPackageArchiveInfo(file.getAbsolutePath(),flags),installed=pm.getPackageInfo(context.getPackageName(),flags);
        long version=next==null?-1:Build.VERSION.SDK_INT>=28?next.getLongVersionCode():next.versionCode;
        if(next==null||!targetPackage().equals(next.packageName)||version!=expected.versionCode||!expected.versionName.equals(next.versionName)||!candidateAllowed(expected))throw new IllegalArgumentException("APK 的包名或版本与更新清单不符。");
        if(next.applicationInfo==null||next.applicationInfo.minSdkVersion!=expected.minSdk||next.applicationInfo.minSdkVersion>Build.VERSION.SDK_INT)throw new IllegalArgumentException("安装包系统版本要求与清单不符，或不支持当前 Android 版本。");
        if(ApkManifest.debuggable(pm,file,next)!=expected.legacyPublicDebug())throw new IllegalArgumentException("安装包调试标志与分发类型不符。");
        AppDistribution actual=AppDistribution.archive(next);
        if(actual.preview!=administrator||administrator&&(actual.revision!=expected.previewRevision||actual.releaseCode!=expected.releaseVersionCode)||!administrator&&actual.releaseCode!=0&&actual.releaseCode!=expected.versionCode)throw new IllegalArgumentException("安装包渠道或测试修订与清单不符。");
        Signature[] a=Build.VERSION.SDK_INT>=28?(next.signingInfo==null?null:next.signingInfo.getApkContentsSigners()):next.signatures;
        Signature[] b=Build.VERSION.SDK_INT>=28?(installed.signingInfo==null?null:installed.signingInfo.getApkContentsSigners()):installed.signatures;
        if(a==null||b==null||a.length==0||a.length!=b.length||!new HashSet<>(Arrays.asList(a)).equals(new HashSet<>(Arrays.asList(b))))throw new IllegalArgumentException("安装包签名与当前 App 不一致。");
    }
    void install(Activity a){
        if(!canPresent(a)||!ready()||busy()||openingInstaller)return;
        if(ModuleDownloads.get(context).active()){error="请先完成或取消正在进行的模块下载/安装。";changed();return;}
        if(administrator){
            installAuthorizing=true;changed();final long owner=adminOwner;final String file=verifiedName;
            io.execute(()->{try{api.refreshSession();if(owner!=api.sessionGeneration()||!api.isAdministrator())throw new IllegalArgumentException("管理权限已失效。");ui.post(()->{installAuthorizing=false;if(owner==api.sessionGeneration()&&api.isAdministrator()&&file.equals(verifiedName))installAuthorized(a);else sessionChanged();});}catch(Exception e){ui.post(()->{installAuthorizing=false;sessionChanged();fail(e);});}});return;
        }
        installAuthorized(a);
    }
    private void installAuthorized(Activity a){
        if(!ready()||a.isFinishing()||a.isDestroyed())return;
        if(!a.getPackageManager().canRequestPackageInstalls()){
            if(ModalDialogs.isShowing(a))return;
            new ModalDialogs.Builder(a).setTitle("允许安装更新").setMessage("打开本 App 的安装权限后，仍由系统确认安装。")
                    .setNegativeButton("取消",null).setPositiveButton("打开设置",(d,w)->{
                        try{installRequested=true;a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+context.getPackageName())));}
                        catch(Exception e){installRequested=false;fail(e);}
                    }).show();return;
        }
        installRequested=false;verifying=true;moduleStatus="正在检查已下载模块…";error="";changed();final long ticket=generation;final UpdateManifest expected=release;final File base=verifiedFile();
        io.execute(()->{try{
            validatePackage(base,expected);
            Map<String,File> modules=expected.modulesEmbedded?OfflineModules.prepare(context,base,expected,()->ticket!=generation,text->ui.post(()->{if(ticket==generation){moduleStatus=text;changed();}})):ModuleUpdates.prepare(context,expected,()->ticket!=generation,text->ui.post(()->{if(ticket==generation){moduleStatus=text;changed();}}));
            if(ticket!=generation)return;
            if(!modules.isEmpty()||!ModuleStore.installedNative(context).isEmpty()){
                ModuleInstaller.commit(context,installReceipt(),base,modules,()->ticket!=generation);
                ui.post(()->{if(ticket==generation){verifying=false;moduleStatus="";openingInstaller=true;changed();}});
            }else ui.post(()->{if(ticket==generation){verifying=false;moduleStatus="";openBaseInstaller(a);}});
        }catch(Exception e){ui.post(()->{if(ticket==generation){verifying=false;moduleStatus="";openingInstaller=false;fail(e);}});}});
    }
    private void openBaseInstaller(Activity a){
        if(a.isFinishing()||a.isDestroyed()){openingInstaller=false;changed();return;}
        try{
            openingInstaller=true;Intent intent=new Intent(Intent.ACTION_VIEW).setDataAndType(Uri.parse("content://"+context.getPackageName()+".updates/"+verifiedName),"application/vnd.android.package-archive");
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);a.startActivity(intent);
        }catch(Exception e){openingInstaller=false;fail(e);}
    }
    void installerResult(String receipt,int status,String message,Intent confirmation){ui.post(()->{
        if(!ownsInstallReceipt(receipt)||administrator&&(adminOwner!=api.sessionGeneration()||!api.isAdministrator()))return;
        if(status==PackageInstaller.STATUS_PENDING_USER_ACTION){if(confirmation==null){openingInstaller=false;error="系统未提供安装确认窗口，请重试。";changed();return;}awaitingModuleInstall=true;moduleInstallConfirmation=confirmation;Activity a=activity();if(a!=null)resumeInstall(a);changed();}
        else{moduleInstallConfirmation=null;awaitingModuleInstall=false;openingInstaller=false;if(status!=PackageInstaller.STATUS_SUCCESS){error=status==PackageInstaller.STATUS_FAILURE_ABORTED?"已取消系统安装，可稍后继续":"系统安装失败："+message;}changed();}
    });}
    void resumeInstall(Activity a){if(administrator&&(adminOwner!=api.sessionGeneration()||!api.isAdministrator())){sessionChanged();return;}if(!canPresent(a))return;if(moduleInstallConfirmation!=null){Intent intent=moduleInstallConfirmation;moduleInstallConfirmation=null;try{a.startActivity(intent);}catch(Exception e){awaitingModuleInstall=false;openingInstaller=false;fail(e);}return;}if(installRequested){installRequested=false;if(a.getPackageManager().canRequestPackageInstalls())install(a);}}
    void clearDownloadedPackages(){
        if(busy()||otherBusy()||openingInstaller){error="请等待下载、校验或安装操作结束后再清理。";changed();return;}
        clearingPackages=true;installRequested=false;error="";changed();
        io.execute(()->{
            Exception issue=null;
            try{TemporaryStorage.clearPackages(context.getCacheDir(),context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS));}
            catch(Exception e){issue=e;}
            Exception failure=issue;
            ui.post(()->{
                clearingPackages=false;if(!verifiedFile().isFile())verifiedName="";
                if(failure!=null)error=failure.getMessage();
                else {verifiedName="";Activity a=activity();if(a!=null)Toast.makeText(a,"已下载安装包已清理",Toast.LENGTH_SHORT).show();}
                save();changed();
            });
        });
    }
    void cancelDownload(){++generation;++privateTicket;if(administrator)api.cancelAdminApk();privateDownloading=false;ui.removeCallbacks(poll);if(downloadId!=-1)downloads().remove(downloadId);downloadId=-1;verifying=false;moduleStatus="";progress=-1;downloadState="";save();changed();}
    private File verifiedFile(){return new File(new File(context.getCacheDir(),"updates"),verifiedName.matches("verified-[A-Za-z0-9_-]+\\.apk")?verifiedName:"missing");}
    private void deleteVerified(){if(!verifiedName.isEmpty())verifiedFile().delete();verifiedName="";}
    private void clearStored(){if(downloadId!=-1)downloads().remove(downloadId);downloadId=-1;downloadAttempt=0;checkedSource="";sourceDiagnostics="";deleteVerified();release=null;prefs.edit().remove(KEY+"manifest").remove(KEY+"download").remove(KEY+"verified").remove(KEY+"source").remove(KEY+"download_attempt").remove(KEY+"checked_source").remove(KEY+"source_diagnostics").apply();}
    private void save(){SharedPreferences.Editor edit=prefs.edit().putString(KEY+"source",source).putLong(KEY+"download",downloadId).putInt(KEY+"download_attempt",downloadAttempt).putString(KEY+"checked_source",checkedSource).putString(KEY+"source_diagnostics",sourceDiagnostics).putString(KEY+"verified",verifiedName);if(release!=null)edit.putString(KEY+"manifest",release.json());else edit.remove(KEY+"manifest");edit.apply();}
    private void fail(Exception e){error=e instanceof IllegalArgumentException?e.getMessage():FailureState.title(e);save();changed();}
    private static boolean networkAvailable(Context context){ConnectivityManager cm=(ConnectivityManager)context.getSystemService(Context.CONNECTIVITY_SERVICE);NetworkCapabilities caps=cm==null?null:cm.getNetworkCapabilities(cm.getActiveNetwork());return caps!=null&&caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);}
}
