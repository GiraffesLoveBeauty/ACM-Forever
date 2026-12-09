package com.giraffeslovebeauty.acmforever;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.function.*;
import java.util.zip.*;
import org.json.JSONObject;

/** Reads only the four exact signed module archives carried by a complete APK. */
final class OfflineBundle implements AutoCloseable {
    static final String PREFIX="assets/offline-modules/",INDEX=PREFIX+"modules.json";
    private final ZipFile zip;
    final JSONObject index;
    final Map<String,ModuleSpec> modules;
    private OfflineBundle(ZipFile zip,JSONObject index,Map<String,ModuleSpec> modules){this.zip=zip;this.index=index;this.modules=modules;}
    /** Older admin APIs whitelist manifest fields; versioned contract survives that filtering. */
    static boolean requiredVersion(String version){
        if(!version.matches("[0-9]+\\.[0-9]+\\.[0-9]+"))return false;
        String[] parts=version.split("\\.");java.math.BigInteger major=new java.math.BigInteger(parts[0]),minor=new java.math.BigInteger(parts[1]),patch=new java.math.BigInteger(parts[2]);
        return major.compareTo(java.math.BigInteger.ONE)>0||major.equals(java.math.BigInteger.ONE)&&(minor.signum()>0||patch.compareTo(java.math.BigInteger.valueOf(6))>=0);
    }
    static boolean present(File apk)throws IOException{try(ZipFile zip=new ZipFile(apk)){return zip.getEntry(INDEX)!=null;}}
    static OfflineBundle open(File apk,int code,String version,String previewTag)throws Exception{
        ZipFile zip=new ZipFile(apk);boolean ready=false;
        try{
            ZipEntry entry=zip.getEntry(INDEX);if(entry==null||entry.isDirectory()||entry.getSize()>65536)throw new IOException("完整离线模块清单缺失或损坏，请重新安装完整 APK");
            JSONObject index;try(InputStream in=zip.getInputStream(entry)){index=new JSONObject(new String(read(in,65536),StandardCharsets.UTF_8));}
            if(index.optInt("offlineBundleVersion")!=1||!index.optString("distribution").equals(previewTag.isEmpty()?"release":"preview"))throw new IOException("离线模块渠道不一致");
            Map<String,ModuleSpec> modules=ModuleSpec.storedCatalog(index,code,version,previewTag);
            Set<String> expected=new HashSet<>();expected.add(INDEX);for(String id:ModuleSpec.IDS)expected.add(PREFIX+ModuleSpec.filename(id));
            Set<String> seen=new HashSet<>();int count=0;
            for(Enumeration<? extends ZipEntry> entries=zip.entries();entries.hasMoreElements();){ZipEntry item=entries.nextElement();if(++count>20000)throw new IOException("APK条目过多");String name=item.getName();if(!seen.add(name))throw new IOException("APK存在重复条目");if(name.startsWith(PREFIX)&&(!expected.contains(name)||item.isDirectory()))throw new IOException("离线包包含未知条目");if(name.toLowerCase(Locale.ROOT).endsWith(".apk")&&!expected.contains(name))throw new IOException("离线包包含无关安装包");}
            for(String name:expected)if(!seen.contains(name))throw new IOException("完整离线包缺少模块文件");
            for(ModuleSpec spec:modules.values())if(zip.getEntry(PREFIX+ModuleSpec.filename(spec.id)).getSize()!=spec.size)throw new IOException("内置模块大小与清单不一致");
            ready=true;return new OfflineBundle(zip,index,modules);
        }finally{if(!ready)zip.close();}
    }
    void copy(ModuleSpec wanted,File destination,BooleanSupplier cancelled,LongConsumer progress)throws Exception{
        ModuleSpec actual=modules.get(wanted.id);
        if(actual==null||actual.versionCode!=wanted.versionCode||!actual.previewTag.equals(wanted.previewTag)||actual.size!=wanted.size||!actual.sha256.equals(wanted.sha256))throw new IOException("内置模块与目标版本不一致");
        File parent=destination.getParentFile();if(!parent.isDirectory()&&!parent.mkdirs())throw new IOException("无法创建本机模块目录");
        File partial=File.createTempFile("offline-",".part",parent);
        try{
            try(InputStream in=zip.getInputStream(zip.getEntry(PREFIX+ModuleSpec.filename(actual.id)));FileOutputStream out=new FileOutputStream(partial)){
                byte[] buffer=new byte[16384];long total=0;int n;while((n=in.read(buffer))!=-1){if(cancelled.getAsBoolean())throw new IOException("已取消启用");total+=n;if(total>actual.size)throw new IOException("内置模块超过大小限制");out.write(buffer,0,n);progress.accept(total);}out.getFD().sync();if(total!=actual.size)throw new IOException("内置模块不完整");
            }
            if(cancelled.getAsBoolean())throw new IOException("已取消启用");
            if(!ModuleFiles.hash(partial).equals(actual.sha256))throw new IOException("内置模块SHA-256校验失败");
            Files.move(partial.toPath(),destination.toPath(),StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);
        }finally{Files.deleteIfExists(partial.toPath());}
    }
    private static byte[] read(InputStream in,int limit)throws IOException{ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buffer=new byte[4096];int n;while((n=in.read(buffer))!=-1){if(out.size()+n>limit)throw new IOException("离线模块清单过大");out.write(buffer,0,n);}return out.toByteArray();}
    @Override public void close()throws IOException{zip.close();}
}
