package com.giraffeslovebeauty.acmforever;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.json.*;
import org.junit.*;
import static org.junit.Assert.*;

/** Real ZIP extraction, cancellation and identity bounds; signatures have separate tests. */
public class OfflineBundleTest {
    private Path root;private JSONObject index;private Map<String,byte[]> content;
    @Before public void setup()throws Exception{
        root=Files.createTempDirectory("offline-unit-");content=new LinkedHashMap<>();JSONArray rows=new JSONArray();
        for(String id:ModuleSpec.IDS){byte[] bytes=("fixture "+id).getBytes();content.put(OfflineBundle.PREFIX+ModuleSpec.filename(id),bytes);File f=root.resolve(id).toFile();Files.write(f.toPath(),bytes);rows.put(new JSONObject().put("id",id).put("kind",ModuleSpec.nativeModule(id)?"native":"assets").put("sizeBytes",bytes.length).put("sha256",ModuleFiles.hash(f)).put("url",UpdateSources.asset("1.0.6",ModuleSpec.filename(id),false)));}
        index=new JSONObject().put("schemaVersion",1).put("offlineBundleVersion",1).put("versionCode",51).put("versionName","1.0.6").put("distribution","release").put("modules",rows);
    }
    @After public void cleanup()throws Exception{ModuleFiles.remove(root.toFile());}
    private File apk()throws Exception{File apk=root.resolve(UUID.randomUUID()+".apk").toFile();try(ZipOutputStream zip=new ZipOutputStream(new FileOutputStream(apk))){zip.putNextEntry(new ZipEntry(OfflineBundle.INDEX));zip.write(index.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));zip.closeEntry();for(Map.Entry<String,byte[]> item:content.entrySet()){zip.putNextEntry(new ZipEntry(item.getKey()));zip.write(item.getValue());zip.closeEntry();}}return apk;}
    @Test public void onlyRequestedModuleExtracted()throws Exception{
        try(OfflineBundle bundle=OfflineBundle.open(apk(),51,"1.0.6","")){File target=root.resolve("extracted/module.acmpack").toFile();List<Long> progress=new ArrayList<>();bundle.copy(bundle.modules.get("cat-art"),target,()->false,progress::add);assertArrayEquals(content.get(OfflineBundle.PREFIX+ModuleSpec.filename("cat-art")),Files.readAllBytes(target.toPath()));assertEquals(1,target.getParentFile().list().length);assertEquals(Long.valueOf(target.length()),progress.get(progress.size()-1));}
    }
    @Test public void cancelledOrCorruptCopyKeepsPreviousAndCleansTemporary()throws Exception{
        File target=root.resolve("out/module").toFile();target.getParentFile().mkdirs();Files.write(target.toPath(),new byte[]{7});
        try(OfflineBundle bundle=OfflineBundle.open(apk(),51,"1.0.6","")){assertThrows(IOException.class,()->bundle.copy(bundle.modules.get("cat-art"),target,()->true,n->{}));}
        content.put(OfflineBundle.PREFIX+ModuleSpec.filename("cat-art"),"fixture cat-brt".getBytes());
        try(OfflineBundle bundle=OfflineBundle.open(apk(),51,"1.0.6","")){assertThrows(IOException.class,()->bundle.copy(bundle.modules.get("cat-art"),target,()->false,n->{}));}
        assertArrayEquals(new byte[]{7},Files.readAllBytes(target.toPath()));assertEquals(1,target.getParentFile().list().length);
    }
    @Test public void wrongVersionAndPreviewScopeRejected()throws Exception{
        File apk=apk();assertThrows(Exception.class,()->OfflineBundle.open(apk,50,"1.0.6",""));assertThrows(Exception.class,()->OfflineBundle.open(apk,51,"1.0.5",""));assertThrows(Exception.class,()->OfflineBundle.open(apk,51,"1.0.6","v1.0.6-preview.1"));
    }
    @Test public void unknownMissingAndOversizedEntriesRejected()throws Exception{
        content.put("assets/unrelated.apk",new byte[]{1});assertThrows(IOException.class,()->OfflineBundle.open(apk(),51,"1.0.6",""));content.remove("assets/unrelated.apk");
        content.remove(OfflineBundle.PREFIX+ModuleSpec.filename("cat-art"));assertThrows(IOException.class,()->OfflineBundle.open(apk(),51,"1.0.6",""));
        index.put("padding","x".repeat(65536));assertThrows(IOException.class,()->OfflineBundle.open(apk(),51,"1.0.6",""));
    }
}
