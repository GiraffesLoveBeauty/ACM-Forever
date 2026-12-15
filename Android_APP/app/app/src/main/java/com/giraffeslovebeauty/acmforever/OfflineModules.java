package com.giraffeslovebeauty.acmforever;

import android.content.Context;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** No extraction at startup. Local activation never contacts a release or business server. */
final class OfflineModules {
    private static volatile String checkedApk="";
    private static volatile boolean bundled;
    private OfflineModules(){}
    static File installedApk(Context c){return new File(c.getApplicationInfo().sourceDir);}
    static boolean bundled(Context c){
        String path=c.getApplicationInfo().sourceDir;
        if(!path.equals(checkedApk))synchronized(OfflineModules.class){if(!path.equals(checkedApk)){try{bundled=OfflineBundle.present(new File(path));}catch(IOException failure){bundled=false;}checkedApk=path;}}
        return bundled;
    }
    static Map<String,ModuleSpec> catalog(Context c)throws Exception{
        AppDistribution installed=AppDistribution.installed(c);String tag=installed.preview?"v"+ModuleStore.version(c)+"-preview."+installed.revision:"";
        try(OfflineBundle bundle=OfflineBundle.open(installedApk(c),ModuleStore.code(c),ModuleStore.version(c),tag)){saveCatalog(c,bundle);return bundle.modules;}
    }
    static boolean copy(Context c,ModuleSpec spec,File target,ModuleNetwork.Progress progress,ModuleNetwork.Cancelled cancelled)throws Exception{
        ModuleScope current=ModuleStore.installedScope(c);
        if(!bundled(c)||spec.versionCode!=current.code||!spec.previewTag.equals(current.tag))return false;
        try(OfflineBundle bundle=OfflineBundle.open(installedApk(c),current.code,ModuleStore.version(c),current.tag)){bundle.copy(spec,target,cancelled::get,progress::update);}
        return true;
    }
    static Map<String,File> prepare(Context c,File apk,UpdateManifest release,ModuleNetwork.Cancelled cancelled,java.util.function.Consumer<String> status)throws Exception{
        Map<String,File> nativeFiles=new LinkedHashMap<>();Set<String> selected=ModuleStore.enabled(c);
        Set<String> eligible=ModuleStore.updateSelection(c);selected.retainAll(eligible);
        try(OfflineBundle bundle=OfflineBundle.open(apk,(int)release.versionCode,release.versionName,release.previewTag)){
            saveCatalog(c,bundle);
            for(String id:selected){
                if(cancelled.get())throw new IOException("已取消模块更新");
                ModuleSpec spec=bundle.modules.get(id);File file=ModuleStore.archive(c,spec);status.accept("正在从完整 APK 准备"+ModuleSpec.name(id)+"…");
                if(!ModuleSpec.nativeModule(id)&&ModuleStore.reuse(c,spec))continue;
                boolean valid=false;if(file.isFile())try{ModuleFiles.verify(file,spec,ModuleStore.trusted(c));valid=true;}catch(Exception ignored){}
                if(!valid)bundle.copy(spec,file,cancelled::get,bytes->{});
                ModuleFiles.verify(file,spec,ModuleStore.trusted(c));if(cancelled.get())throw new IOException("已取消模块更新");
                if(ModuleSpec.nativeModule(id))nativeFiles.put(id,file);else ModuleStore.installAssets(c,spec);
            }
        }
        return nativeFiles;
    }
    private static void saveCatalog(Context c,OfflineBundle bundle)throws Exception{
        File target=new File(ModuleStore.root(c,bundle.modules.get("cat-art")),"catalog.json"),parent=target.getParentFile();
        if(!parent.isDirectory()&&!parent.mkdirs())throw new IOException("无法保存内置模块信息");
        byte[] bytes=bundle.index.toString().getBytes(StandardCharsets.UTF_8);File partial=File.createTempFile("catalog-",".part",parent);
        try{try(FileOutputStream out=new FileOutputStream(partial)){out.write(bytes);out.getFD().sync();}Files.move(partial.toPath(),target.toPath(),StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);}finally{Files.deleteIfExists(partial.toPath());}
    }
}
