package com.giraffeslovebeauty.acmforever;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.*;
import android.widget.*;

/** Public formal updates only. Never restores a login or opens account/settings pages. */
public final class LoginUpdateActivity extends Activity {
    private AppUpdates updates;
    private TextView status,notes,error,source;
    private Button check,download,install,cancel,reset;
    private CheckBox modules;
    private boolean initial,painting;
    private int dp(int value){return MobileStyle.dp(this,value);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);AppAppearance.load(this);AppAppearance.window(this);
        // Do not use updatesFor(intent): recovery can never select the private channel.
        updates=((AcmApplication)getApplication()).updates();initial=state==null;
        LinearLayout root=new SpacedLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setFitsSystemWindows(true);root.setBackground(ProfileCover.drawable(this));AppAppearance.content(this,root);
        LinearLayout header=new LinearLayout(this);header.setGravity(Gravity.CENTER_VERTICAL);header.setPadding(dp(12),dp(8),dp(12),dp(8));header.setBackgroundColor(MobileStyle.CHROME);
        ImageButton back=new ImageButton(this);MobileStyle.flat(back);back.setBackgroundColor(Color.TRANSPARENT);back.setImageDrawable(AppIcons.get(this,"back",MobileStyle.TEXT));back.setContentDescription("返回登录");back.setOnClickListener(v->finish());header.addView(back,new LinearLayout.LayoutParams(dp(48),dp(48)));header.addView(text("检查更新 / 修复安装",20));root.addView(header);
        ScrollView scroll=new ScrollView(this);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout body=new SpacedLayout(this);body.setOrientation(LinearLayout.VERTICAL);body.setPadding(dp(16),dp(16),dp(16),dp(24));scroll.addView(body);
        body.addView(text("无需登录，通过公开发布源检查正式版。业务服务器不可用时也可下载安装修复版；账号与本机设置会保留。",14));
        body.addView(text("当前版本 · "+updates.currentName()+(updates.previewInstalled()?" · 测试版":""),18));
        status=text("",16);status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);body.addView(status);
        error=text("",14);error.setTextColor(ErrorModule.ink());error.setPadding(dp(16),dp(16),dp(16),dp(16));ErrorModule.style(error);LinearLayout.LayoutParams bounds=new LinearLayout.LayoutParams(-1,-2);bounds.topMargin=dp(16);bounds.bottomMargin=dp(12);body.addView(error,bounds);
        notes=text("",14);body.addView(notes);
        check=button(body,"检查更新",()->updates.check(true));download=button(body,"下载安装包",()->updates.openDownload(this));install=button(body,"安装新版",()->updates.install(this));cancel=button(body,"取消下载",updates::cancelDownload);
        modules=new CheckBox(this);modules.setText(R.string.update_acquired_modules);modules.setMinHeight(dp(48));body.addView(modules);modules.setOnCheckedChangeListener((view,value)->{if(!painting)ModuleStore.updateTogether(this,value);});
        if(OfflineModules.bundled(this))modules.setVisibility(View.GONE);
        body.addView(text(OfflineModules.bundled(this)?"完整 APK 已包含所有配套模块；只衔接已启用模块，未启用的继续保持关闭。无需连接业务服务器或单独下载模块。":"模块下载失败时，可取消勾选后重试安装基础包。旧模块文件和设置会保留，不匹配的原生模块需登录后更新。",12));
        source=text("",12);source.setTextIsSelectable(true);body.addView(source);
        reset=button(body,"恢复默认更新源",()->{updates.source("");updates.check(true);});
        body.addView(text("默认优先 Gitee，不可用时尝试 GitHub。仅安装包名、版本、哈希及签名均通过校验的正式版，安装由 Android 系统确认。",12));
        refresh();AppAppearance.paintFields(root);
    }
    private TextView text(String value,int size){TextView view=new TextView(this);view.setText(value);view.setTextSize(size);view.setTextColor(MobileStyle.TEXT);view.setPadding(0,dp(6),0,dp(8));return view;}
    private Button button(LinearLayout parent,String label,Runnable action){Button view=new Button(this);view.setText(label);MobileStyle.button(view,false);view.setOnClickListener(v->{if(!ModalDialogs.isShowing(this))action.run();});parent.addView(view,new LinearLayout.LayoutParams(-1,-2));return view;}
    private void refresh(){
        if(isFinishing()||isDestroyed())return;painting=true;
        try{status.setText(updates.status());notes.setText(updates.notes());notes.setVisibility(updates.notes().isEmpty()?View.GONE:View.VISIBLE);error.setText(updates.error());error.setVisibility(updates.error().isEmpty()?View.GONE:View.VISIBLE);source.setText(updates.sourceStatus());check.setEnabled(!updates.operationActive());reset.setEnabled(!updates.operationActive());download.setVisibility(updates.available()&&!updates.ready()?View.VISIBLE:View.GONE);download.setEnabled(!updates.operationActive());install.setVisibility(updates.ready()?View.VISIBLE:View.GONE);install.setEnabled(!updates.operationActive());cancel.setVisibility(updates.downloading()?View.VISIBLE:View.GONE);modules.setChecked(ModuleStore.updateTogether(this));modules.setEnabled(!updates.operationActive());}
        finally{painting=false;}
    }
    @Override protected void onResume(){super.onResume();if(!LoginGate.publicUpdate(this))return;updates.attach(this,this::refresh);updates.resumeInstall(this);if(initial){initial=false;if(!updates.busy()&&!updates.ready())updates.check(true);}}
    @Override protected void onPause(){updates.detach(this);super.onPause();}
    @Override protected void onDestroy(){ModalDialogs.close(this);super.onDestroy();}
}
