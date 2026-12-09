"""Real ZIP transaction tests; fixture payloads do not claim Android signatures."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import offline_bundle as bundle
import create_update_manifest as update


class OfflineBundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.base=self.root/'base.apk';self.out=self.root/'full.apk'
        with ZipFile(self.base,'w') as z:
            z.writestr('AndroidManifest.xml',b'fixture manifest')
            z.writestr('META-INF/OLD.RSA',b'old signature')
            z.writestr('assets/reader/index.html',b'reader')
        rows=[]
        for module in bundle.IDS:
            data=('fixture '+module).encode();(self.root/bundle.filename(module)).write_bytes(data)
            rows.append(dict(id=module,kind='native' if module in ('advanced','admin') else 'assets',sizeBytes=len(data),sha256=hashlib.sha256(data).hexdigest(),url='https://github.com/GiraffesLoveBeauty/ACM-Forever/releases/download/v1.0.6/'+bundle.filename(module)))
        self.index=dict(schemaVersion=1,offlineBundleVersion=1,distribution='release',versionName='1.0.6',versionCode=51,modules=rows)

    def make(self,index=None):
        bundle.embed(self.base,index or self.index,self.root,self.out);return self.out

    def test_four_exact_archives_base_untouched_and_old_signature_removed(self):
        before=self.base.read_bytes();self.make()
        self.assertEqual(bundle.verify(self.out,self.index),self.index)
        self.assertEqual(self.base.read_bytes(),before)
        with ZipFile(self.out) as z:
            self.assertNotIn('META-INF/OLD.RSA',z.namelist())
            self.assertEqual(z.read('assets/reader/index.html'),b'reader')
            for module in bundle.IDS:self.assertEqual(z.read(bundle.PREFIX+bundle.filename(module)),(self.root/bundle.filename(module)).read_bytes())

    def test_legacy_archive_accepted_but_cannot_claim_complete(self):
        self.assertIsNone(bundle.verify(self.base))
        with self.assertRaises(ValueError):bundle.verify(self.base,self.index)
        self.assertFalse(bundle.required('1.0.5'));self.assertTrue(bundle.required('1.0.6'))

    def test_wrong_code_name_and_channel_cannot_install(self):
        self.make()
        for key,value in [('versionCode',50),('versionName','1.0.5'),('distribution','preview'),('previewTag','v1.0.6-preview.1')]:
            expected=dict(self.index);expected[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):bundle.verify(self.out,expected)

    def test_preview_revision_isolated(self):
        index=copy.deepcopy(self.index);index.update(distribution='preview',previewTag='v1.0.6-preview.2',versionCode=50)
        for row in index['modules']:row['url']=row['url'].replace('/v1.0.6/','/v1.0.6-preview.2/')
        self.make(index);bundle.verify(self.out,index)
        wrong=dict(index,previewTag='v1.0.6-preview.1')
        with self.assertRaises(ValueError):bundle.verify(self.out,wrong)
        index.pop('previewTag')
        with self.assertRaises(ValueError):bundle.validate_index(index)

    def test_missing_unknown_duplicate_and_unrelated_entries_fail_closed(self):
        for entry in ['assets/other.apk',bundle.PREFIX+'extra.acmpack',bundle.INDEX]:
            self.make()
            with ZipFile(self.out,'a') as z:z.writestr(entry,b'bad')
            with self.subTest(entry=entry),self.assertRaises(ValueError):bundle.verify(self.out)
        self.make()
        with ZipFile(self.out) as z:content={name:z.read(name) for name in z.namelist() if name!=bundle.PREFIX+bundle.filename('cat-art')}
        with ZipFile(self.out,'w') as z:
            for name,data in content.items():z.writestr(name,data)
        with self.assertRaises(ValueError):bundle.verify(self.out)

    def test_corrupt_payload_and_invalid_size_rejected_before_embedding(self):
        file=self.root/bundle.filename('cat-art');file.write_bytes(b'x'*file.stat().st_size)
        with self.assertRaises(ValueError):self.make()
        for size in [0,True,16*1024*1024+1]:
            index=copy.deepcopy(self.index);index['modules'][0]['sizeBytes']=size
            with self.assertRaises(ValueError):bundle.validate_index(index)

    def test_final_manifest_identifies_complete_payload(self):
        self.make();meta=dict(packageName=update.PACKAGE,versionName='1.0.6',versionCode=51,minSdk=26)
        history=dict(schemaVersion=1,currentVersionCode=51,entries=[dict(versionName='1.0.6')])
        result=update.manifest_for(self.out,meta,history,tag='v1.0.6',repository='GiraffesLoveBeauty/ACM-Forever',server='https://github.com',notes='fixture')
        self.assertTrue(result['modulesEmbedded']);self.assertEqual(result['sizeBytes'],self.out.stat().st_size)
        self.assertEqual(result['sha256'],hashlib.sha256(self.out.read_bytes()).hexdigest())
        self.assertTrue(result['modulesUrl'].endswith('/v1.0.6/modules.json'))

    def test_publish_requires_identical_embedded_and_legacy_modules(self):
        import tag_release
        self.make();apk=self.root/'acmforever-1.0.6.apk';apk.write_bytes(self.out.read_bytes())
        external=copy.deepcopy(self.index);external.pop('offlineBundleVersion');external.pop('distribution')
        path=self.root/'modules.json';path.write_text(json.dumps(external),encoding='utf-8')
        manifest=dict(versionName='1.0.6',versionCode=51,distribution='release',modulesEmbedded=True,modulesUrl='https://github.com/GiraffesLoveBeauty/ACM-Forever/releases/download/v1.0.6/modules.json')
        self.assertEqual(len(tag_release.module_assets(self.root,manifest,'GiraffesLoveBeauty/ACM-Forever')),5)
        manifest['modulesEmbedded']=False
        with self.assertRaises(ValueError):tag_release.module_assets(self.root,manifest,'GiraffesLoveBeauty/ACM-Forever')
        manifest['modulesEmbedded']=True;external['modules'][0]['sha256']='a'*64;path.write_text(json.dumps(external),encoding='utf-8')
        with self.assertRaises(ValueError):tag_release.module_assets(self.root,manifest,'GiraffesLoveBeauty/ACM-Forever')


if __name__=='__main__':unittest.main()
