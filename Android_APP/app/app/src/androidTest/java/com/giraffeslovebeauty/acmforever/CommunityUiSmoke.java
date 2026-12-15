package com.giraffeslovebeauty.acmforever;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.os.Bundle;
import android.provider.MediaStore;
import android.net.Uri;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;

/** Synthetic transport only; verifies image attachment and the account-owned header loader. */
final class CommunityUiSmoke {
    private final Instrumentation test;private final Context app;private Activity activity;private ApiClient api;
    private static final String HASH="0123456789abcdef0123456789abcdef";
    private static final String MATH="# 公式阅读验证\n\n行内 $a_1+b_2$ 与 \\(\\frac{a_1}{b_2}\\)。\n\n\\[\n\\begin{bmatrix}a&b\\\\c&d\\end{bmatrix}\n\\]\n\n$$\n\\begin{aligned}\nx_1&=y_2\\\\\n\nz_3&=w_4\n\\end{aligned}\n$$\n\n价格 \\$5 与 \\$10。`$literal$`\n\n```tex\n\\(code_1+code_2\\)\n```";
    private static final String EXPECTED_MATH=new JSONArray(Arrays.asList("a_1+b_2","\\frac{a_1}{b_2}","\\begin{bmatrix}a&b\\\\c&d\\end{bmatrix}","\\begin{aligned}\nx_1&=y_2\\\\\n\nz_3&=w_4\n\\end{aligned}")).toString();
    private static final String SUMMARY_TAIL=String.join("",Collections.nCopies(8,"这是一段用于检查三行省略的训练讨论摘要。"));
    private static final String EXCERPT="# 训练预览\n\n**重点** [题解](https://example.invalid/wiki)\n![图片](/api/forum/images/"+HASH+")\n> `代码` ~~删除线~~\n"+SUMMARY_TAIL;
    private static final String PLAIN_EXCERPT="训练预览 重点 题解 代码 删除线 "+SUMMARY_TAIL;
    private static byte[] png;private static volatile String avatar="/uploads/avatars/first.png",savedBody="";
    private static volatile boolean failUpload,uploadCookie,uploadCsrf,uploadField;
    private static final AtomicInteger uploads=new AtomicInteger();private Uri image;
    private CommunityUiSmoke(Instrumentation test){this.test=test;app=test.getTargetContext();}
    static void run(Instrumentation test){new CommunityUiSmoke(test).run();}
    private void run(){test.runOnMainSync(()->{});Bundle output=new Bundle();int outcome=Activity.RESULT_CANCELED;api=((AcmApplication)app.getApplicationContext()).api();String base=api.getBaseUrl();SharedPreferences prefs=AppAppearance.prefs(app);Map<String,?> settings=new HashMap<>(prefs.getAll());
        java.util.concurrent.atomic.AtomicBoolean completed=new java.util.concurrent.atomic.AtomicBoolean();Thread watchdog=new Thread(()->{try{Thread.sleep(40000);if(completed.get())return;StringBuilder dump=new StringBuilder("FAIL: community verification timeout\n");for(Map.Entry<Thread,StackTraceElement[]> entry:Thread.getAllStackTraces().entrySet()){dump.append(entry.getKey().getName()).append('\n');for(StackTraceElement frame:entry.getValue())dump.append("  ").append(frame).append('\n');}Bundle failure=new Bundle();failure.putString("stream",dump.toString());failure.putBoolean("passed",false);test.finish(Activity.RESULT_CANCELED,failure);}catch(InterruptedException ignored){}},"community-test-watchdog");watchdog.setDaemon(true);watchdog.start();
        try{
            Bitmap bitmap=Bitmap.createBitmap(60,40,Bitmap.Config.ARGB_8888);bitmap.eraseColor(0xff4477bb);ByteArrayOutputStream bytes=new ByteArrayOutputStream();bitmap.compress(Bitmap.CompressFormat.PNG,100,bytes);bitmap.recycle();png=bytes.toByteArray();
            URL.setURLStreamHandlerFactory(protocol->"https".equals(protocol)?new URLStreamHandler(){protected URLConnection openConnection(URL url)throws IOException{if(!"community.test.invalid".equals(url.getHost()))throw new IOException("External traffic forbidden in this test");return new Fixture(url);}}:null);
            // This suite exercises the native graph. Official WebView templates are
            // covered separately; a retained module/theme must not change the fixture.
            prefs.edit().putString("api_base_url","https://community.test.invalid").putBoolean("auto_login",false).putString("theme_source","acm").commit();AppAppearance.load(app);api.setBaseUrl("https://community.test.invalid");api.setNetworkAvailable(()->true);api.login("90000001","Synthetic-Test!");
            activity=test.startActivitySync(new Intent().setClassName(app,MainActivity.class.getName()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
            await(()->desc("筛选社区话题")!=null,6000,"forum");click("排名");click("主页");await(()->avatar.equals(desc("进入账号设置").getTag()),6000,"avatar survives fast tab changes before visiting account/profile");
            main(()->{View code=desc("猫娘代码标志"),copy=desc("社区横幅文字"),art=desc("网页同款最短路径图谱");int[] a=new int[2],b=new int[2],c=new int[2];code.getLocationOnScreen(a);art.getLocationOnScreen(b);copy.getLocationOnScreen(c);check(a[1]<b[1]&&a[0]+code.getWidth()>=b[0]+art.getWidth()-3,"code mark upper right");check(c[0]+copy.getWidth()<=b[0],"copy never overlaps graph");GraphArtView graph=(GraphArtView)art;float scale=Math.min(graph.getWidth()/400f,graph.getHeight()/300f);float x=(graph.getWidth()-400*scale)/2+177*scale,y=(graph.getHeight()-300*scale)/2+47*scale;long time=android.os.SystemClock.uptimeMillis();MotionEvent down=MotionEvent.obtain(time,time,MotionEvent.ACTION_DOWN,x,y,0),up=MotionEvent.obtain(time,time+50,MotionEvent.ACTION_UP,x,y,0);graph.dispatchTouchEvent(down);graph.dispatchTouchEvent(up);down.recycle();up.recycle();check(graph.target()==2&&graph.status().contains("权重 11"),"touch computes a new route");});screenshot("forum-v027.png");
            main(()->{check(desc("放大探索图谱")==null,"explore button removed");desc("网页同款最短路径图谱").performLongClick();check(ModalDialogs.isShowing(activity),"long press opens expanded graph");});screenshot("graph-v027.png");main(()->ModalDialogs.close(activity));
            avatar="/uploads/avatars/second.png";api.refreshSession();click("排名");click("主页");await(()->avatar.equals(desc("进入账号设置").getTag()),5000,"changed avatar refreshes from home");
            excerpts();compose();comments();codeBlocks();roundedImages();
            api.logout();main(()->activity.onBackPressed());api.login("90000001","Synthetic-Test!");main(()->activity.onBackPressed());
            output.putBoolean("passed",true);output.putString("stream","PASS: homepage/own-post/bookmark cards show cleaned three-line summaries and homepage cards still open the post; forum body and composer/comment previews render four TeX formulas without corrupting code or escaped currency; fast-tab and changed-avatar updates, touch-driven shortest paths and expanded graph, system photo selection, WebP multipart image/CSRF/Cookie, Markdown insertion plus cloud autosave, upload failure preserves editor and text.\n");outcome=Activity.RESULT_OK;
        }catch(Throwable e){output.putBoolean("passed",false);output.putString("stream","FAIL: "+android.util.Log.getStackTraceString(e));}
        finally{if(image!=null)app.getContentResolver().delete(image,null,null);if(activity!=null)main(()->{ModalDialogs.close(activity);activity.finish();});try{api.logout();}catch(Exception ignored){}SharedPreferences.Editor restore=prefs.edit().clear();for(Map.Entry<String,?> entry:settings.entrySet()){String key=entry.getKey();Object v=entry.getValue();if(v instanceof String)restore.putString(key,(String)v);else if(v instanceof Boolean)restore.putBoolean(key,(Boolean)v);else if(v instanceof Integer)restore.putInt(key,(Integer)v);else if(v instanceof Long)restore.putLong(key,(Long)v);else if(v instanceof Float)restore.putFloat(key,(Float)v);}restore.apply();api.setBaseUrl(base);AppAppearance.load(app);}
        completed.set(true);watchdog.interrupt();test.finish(outcome,output);
    }
    private void excerpts()throws Exception{
        assertExcerpt();main(()->{View card=desc("话题摘要");while(!card.isClickable()&&card.getParent() instanceof View)card=(View)card.getParent();check(card.isClickable(),"summary belongs to the clickable post card");card.performClick();});await(()->desc("预览评论")!=null,6000,"summary card opens post");main(()->activity.onBackPressed());await(()->desc("筛选社区话题")!=null,6000,"back to forum");
        Activity home=activity;
        for(String kind:new String[]{"posts","bookmarks"}){
            activity=test.startActivitySync(new Intent(app,SpaceActivity.class).putExtra("kind",kind).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));assertExcerpt();main(()->activity.finish());activity=home;
        }
    }
    private void assertExcerpt()throws Exception{
        await(()->{View view=desc("话题摘要");return view instanceof TextView&&((TextView)view).getLayout()!=null;},6000,"rendered card summary");
        main(()->{TextView copy=(TextView)desc("话题摘要");check(PLAIN_EXCERPT.contentEquals(copy.getText()),"summary strips heading, emphasis, links, image markup and newlines like Web");check(copy.getMaxLines()==3&&copy.getEllipsize()==android.text.TextUtils.TruncateAt.END&&copy.getLineCount()<=3,"summary stays within three lines");check(copy.getLayout().getEllipsisCount(copy.getLineCount()-1)>0,"long summaries use a real trailing ellipsis");});
    }
    private void compose()throws Exception{
        ContentValues values=new ContentValues();values.put(MediaStore.Images.Media.DISPLAY_NAME,"acm-ui-smoke.png");values.put(MediaStore.Images.Media.MIME_TYPE,"image/png");image=app.getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI,values);check(image!=null,"test image created");try(OutputStream out=app.getContentResolver().openOutputStream(image)){out.write(png);}
        click("发帖");await(()->desc("发帖正文输入")!=null,6000,"compose editor");View editor=desc("发帖正文输入");main(()->((EditText)editor).setText(MATH));
        pick();await(()->((EditText)desc("发帖正文输入")).getText().toString().contains("![图片](/api/forum/images/"+HASH+")"),6000,"Markdown image inserted");check(editor==desc("发帖正文输入"),"image insert does not rebuild editor");check(uploadCookie&&uploadCsrf&&uploadField,"multipart uses image field and authenticated session");await(()->savedBody.contains(HASH),6000,"attachment auto-saved to cloud");
        click("预览发帖正文");main(()->{check(!ModalDialogs.isShowing(activity),"post preview stays inline");ComposerPreview pane=(ComposerPreview)desc("正文编辑与预览");check(pane.opened()&&!pane.right(),"preview defaults below");check(editor==desc("发帖正文输入"),"preview preserves editor");});assertMath(false,"post-math-v0226.png");
        click("预览切换到右侧");main(()->{ComposerPreview pane=(ComposerPreview)desc("正文编辑与预览");check(pane.right()&&pane.getOrientation()==LinearLayout.HORIZONTAL,"right preview changes layout only");check(editor==desc("发帖正文输入"),"layout preserves editor instance");});
        click("预览切换到下方");click("关闭正文预览");main(()->{ComposerPreview pane=(ComposerPreview)desc("正文编辑与预览");check(!pane.opened(),"inline close hides preview");check(editor==desc("发帖正文输入"),"closing preview preserves editor");});
        String before=((EditText)editor).getText().toString();failUpload=true;int count=uploads.get();pick();await(()->uploads.get()>count&&findPrefix("上传图片失败")!=null,6000,"failed upload red banner");main(()->check(editor==desc("发帖正文输入")&&before.equals(((EditText)editor).getText().toString()),"failed attachment retains all input"));failUpload=false;screenshot("image-failure-v027.png");
    }
    private void pick(){AtomicInteger hits=new AtomicInteger();Instrumentation.ActivityMonitor picker=new Instrumentation.ActivityMonitor(){@Override public Instrumentation.ActivityResult onStartActivity(Intent intent){if(Intent.ACTION_OPEN_DOCUMENT.equals(intent.getAction())){hits.incrementAndGet();return new Instrumentation.ActivityResult(Activity.RESULT_OK,new Intent().setData(image));}return null;}};test.addMonitor(picker);try{click("插入发帖图片");check(hits.get()==1,"system photo picker invoked once");}finally{test.removeMonitor(picker);}}
    private void comments()throws Exception{
        main(()->activity.finish());activity=test.startActivitySync(new Intent().setClassName(app,MainActivity.class.getName()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK).putExtra("club_post_id",8));await(()->desc("预览评论")!=null,6000,"comment preview button");assertMath(false,"forum-math-v0226.png");
        main(()->{EditText input=(EditText)walk(activity.getWindow().getDecorView(),v->v instanceof EditText&&String.valueOf(((EditText)v).getHint()).contains("支持 Markdown"));check(input!=null,"comment editor");input.setText(MATH);});click("预览评论");main(()->check(ModalDialogs.isShowing(activity),"comment preview opens without submitting"));assertMath(true,"comment-math-v0226.png");main(()->ModalDialogs.close(activity));
    }
    private void assertMath(boolean preview,String imageName)throws Exception{
        java.util.concurrent.atomic.AtomicBoolean passed=new java.util.concurrent.atomic.AtomicBoolean();
        await(()->{View root=activity.getWindow().getDecorView();if(preview){try{java.lang.reflect.Field field=ModalDialogs.class.getDeclaredField("visible");field.setAccessible(true);java.lang.ref.WeakReference<?> ref=(java.lang.ref.WeakReference<?>)((Map<?,?>)field.get(null)).get(activity);AlertDialog dialog=ref==null?null:(AlertDialog)ref.get();if(dialog==null)return false;root=dialog.getWindow().getDecorView();}catch(Exception e){throw new AssertionError(e);}}
            ContentView reader=(ContentView)walk(root,v->v instanceof ContentView);if(reader==null)return false;
            reader.evaluateJavascript("(()=>{const a=document.getElementById('article');if(!a)return false;return JSON.stringify([...a.querySelectorAll('annotation[encoding=\"application/x-tex\"]')].map(n=>n.textContent.trim()))==="+JSONObject.quote(EXPECTED_MATH)+"&&!a.querySelector('.katex-error')&&a.querySelector('pre code')?.textContent.trim()==='\\\\(code_1+code_2\\\\)'&&a.textContent.includes('价格 $5 与 $10')&&document.documentElement.scrollWidth<=document.documentElement.clientWidth+1;})()",value->passed.set("true".equals(value)));return passed.get();},7000,"TeX renders in "+imageName+"; code and escaped currency remain literal");screenshot(imageName);
    }
    private void codeBlocks()throws Exception{
        final ContentView[] reader={null};StringBuilder longLine=new StringBuilder();for(int i=0;i<100;i++)longLine.append("long_code_");String markdown="正文中的 `inline code`。\n\n```cpp\nint main() {\n\tconst char* text = \""+longLine+"\";\n\treturn 0;\n}\n```\n\n> 引用中的代码：\n>\n> ```cpp\n> int x = 1;\n> ```\n\n代码框后的中文正文。";
        main(()->{ScrollView scroll=new ScrollView(activity);LinearLayout panel=new LinearLayout(activity);panel.setPadding(24,24,24,24);panel.setOrientation(1);panel.setBackgroundColor(MobileStyle.PANEL);reader[0]=new ContentView(activity,markdown,false,url->{});panel.addView(reader[0]);scroll.addView(panel);activity.setContentView(scroll);});
        java.util.concurrent.atomic.AtomicBoolean passed=new java.util.concurrent.atomic.AtomicBoolean();
        await(()->{reader[0].evaluateJavascript("(()=>{const a=document.getElementById('article'),ps=[...document.querySelectorAll('pre')];if(ps.length!==2)return false;const r=a.getBoundingClientRect(),w=document.documentElement.clientWidth;const aligned=ps.every(p=>{const b=p.getBoundingClientRect(),c=getComputedStyle(p);return b.left>=r.left-1&&b.right<=r.right+1&&c.whiteSpace==='pre'&&c.textAlign==='left'&&c.tabSize==='4';});const p=ps[0];p.scrollLeft=80;return aligned&&p.scrollLeft>0&&document.documentElement.scrollWidth<=w+1&&p.querySelector('code').textContent.includes('\\tconst char*');})()",value->passed.set("true".equals(value)));return passed.get();},6000,"code frames align and long lines scroll internally without expanding body");screenshot("code-block-v027.png");
    }
    private void roundedImages()throws Exception{
        ContentView[] readers=new ContentView[3];java.util.concurrent.atomic.AtomicBoolean[] passed={new java.util.concurrent.atomic.AtomicBoolean(),new java.util.concurrent.atomic.AtomicBoolean(),new java.util.concurrent.atomic.AtomicBoolean()};
        main(()->{ScrollView scroll=new ScrollView(activity);LinearLayout panel=new LinearLayout(activity);panel.setOrientation(LinearLayout.VERTICAL);scroll.addView(panel);activity.setContentView(scroll);String source="![corner](/api/forum/images/"+HASH+")";
            readers[0]=new ContentView(activity,source,false,u->{});readers[1]=ContentView.problem(activity,source,false,u->{});readers[2]=new ContentView(activity,source,false,u->{},new ContentView.OutlineListener(){public void changed(WikiOutline o){}public void anchor(String id){}});
            for(ContentView reader:readers)panel.addView(reader,new LinearLayout.LayoutParams(-1,150));
            CommunityCover cover=new CommunityCover(activity,"/api/forum/images/"+HASH,true);panel.addView(cover);ImageView image=(ImageView)cover.getChildAt(0);check(image.getClipToOutline(),"native community cover clips preview");image.layout(0,0,200,100);android.graphics.Outline outline=new android.graphics.Outline();image.getOutlineProvider().getOutline(image,outline);check(Math.abs(outline.getRadius()-MobileStyle.dp(activity,6))<.1f,"cover has small 6dp corners");
        });
        await(()->{for(int i=0;i<3;i++){final int n=i;readers[i].evaluateJavascript("(()=>{const a=document.querySelector('#article img');return a&&getComputedStyle(a).borderTopLeftRadius==='"+(i==0?"6px":"0px")+"';})()",value->passed[n].set("true".equals(value)));}return passed[0].get()&&passed[1].get()&&passed[2].get();},7000,"community image corners with problem and Wiki unchanged");
    }
    private void main(Runnable work){Throwable[] failure={null};test.runOnMainSync(()->{try{work.run();}catch(Throwable error){failure[0]=error;}});if(failure[0]!=null)throw new AssertionError(failure[0]);}
    private View walk(View view,java.util.function.Predicate<View> match){if(view.getVisibility()!=View.VISIBLE)return null;if(match.test(view))return view;if(view instanceof ViewGroup){ViewGroup group=(ViewGroup)view;for(int i=0;i<group.getChildCount();i++){View v=walk(group.getChildAt(i),match);if(v!=null)return v;}}return null;}
    private View desc(String value){return walk(activity.getWindow().getDecorView(),v->value.contentEquals(v.getContentDescription()==null?"":v.getContentDescription()));}
    private View findPrefix(String value){return walk(activity.getWindow().getDecorView(),v->v instanceof TextView&&((TextView)v).getText().toString().startsWith(value));}
    private void click(String value){main(()->{View view=desc(value);if(view==null)view=walk(activity.getWindow().getDecorView(),v->v instanceof TextView&&value.contentEquals(((TextView)v).getText()));check(view!=null,"control "+value);view.performClick();});test.waitForIdleSync();}
    private void await(java.util.function.BooleanSupplier ready,long timeout,String message)throws Exception{long end=System.currentTimeMillis()+timeout;while(System.currentTimeMillis()<end){boolean[] ok={false};main(()->ok[0]=ready.getAsBoolean());if(ok[0])return;Thread.sleep(80);}throw new AssertionError(message);}
    private void check(boolean value,String message){if(!value)throw new AssertionError(message);}
    private void screenshot(String name)throws Exception{Thread.sleep(200);Bitmap b=test.getUiAutomation().takeScreenshot();try(FileOutputStream out=new FileOutputStream(new File(app.getFilesDir(),name))){b.compress(Bitmap.CompressFormat.PNG,100,out);}finally{b.recycle();}}
    private static final class Fixture extends HttpURLConnection {
        private final ByteArrayOutputStream sent=new ByteArrayOutputStream();Fixture(URL url){super(url);}
        public void connect(){}public void disconnect(){}public boolean usingProxy(){return false;}public OutputStream getOutputStream(){return sent;}
        public Map<String,List<String>> getHeaderFields(){return url.getPath().endsWith("/login")?Collections.singletonMap("Set-Cookie",Collections.singletonList("session=community-fixture; Path=/; Secure; HttpOnly; Max-Age=600")):Collections.emptyMap();}
        public int getResponseCode(){if(url.getPath().equals("/api/mobile/v1/capabilities"))return 404;if(url.getPath().equals("/api/forum/images")){uploads.incrementAndGet();return failUpload?500:201;}return 200;}
        public InputStream getErrorStream(){return new ByteArrayInputStream("{\"message\":\"Synthetic upload failure\"}".getBytes(StandardCharsets.UTF_8));}
        public InputStream getInputStream()throws IOException{String path=url.getPath();if(path.startsWith("/uploads/avatars/")||path.startsWith("/api/forum/images/")){if(path.contains("first"))try{Thread.sleep(500);}catch(InterruptedException ignored){}return new ByteArrayInputStream(png);}String body="{}";
            if(path.endsWith("/auth/me"))body="{\"authenticated\":true,\"csrf_token\":\"test-only\",\"role\":\"member\",\"qq_id\":\"90000001\",\"avatar_url\":\""+avatar+"\"}";
            else if(path.equals("/api/forum/images")){String multipart=sent.toString("ISO-8859-1");uploadCookie=String.valueOf(getRequestProperty("Cookie")).contains("community-fixture");uploadCsrf="test-only".equals(getRequestProperty("X-CSRF-Token"));uploadField=multipart.contains("name=\"image\"")&&multipart.contains("Content-Type: image/webp")&&multipart.contains("WEBP");body="{\"url\":\"/api/forum/images/"+HASH+"\"}";}
            else if(path.equals("/api/forum/categories"))body="[{\"id\":1,\"name\":\"求助\",\"slug\":\"help\"}]";
            else if(path.equals("/api/forum/posts/8"))body="{\"id\":8,\"title\":\"Comment test\",\"body\":"+JSONObject.quote(MATH)+",\"comments\":[]}";
            else if(path.startsWith("/api/forum/drafts")&&sent.size()>0){try{savedBody=new JSONObject(sent.toString("UTF-8")).optString("body");}catch(JSONException e){throw new IOException(e);}body="{\"id\":70,\"edit_version\":1}";}
            else if(path.equals("/api/forum/posts"))body="{\"rows\":[{\"id\":8,\"title\":\"摘要格式验证\",\"excerpt\":"+JSONObject.quote(EXCERPT)+"}],\"total\":1,\"page\":1}";
            else if(path.equals("/api/forum/mine/posts")||path.equals("/api/forum/mine/bookmarks"))body="[{\"id\":8,\"title\":\"摘要格式验证\",\"status\":\"published\",\"excerpt\":"+JSONObject.quote(EXCERPT)+"}]";
            else if(path.equals("/api/community/leaderboard"))body="{\"rows\":[],\"total\":0,\"page\":1}";
            return new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8));}
    }
}
