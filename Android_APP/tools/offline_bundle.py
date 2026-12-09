"""Embed the four already signed modules, then align/sign the only user-facing APK."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_STORED

PREFIX='assets/offline-modules/'
INDEX=PREFIX+'modules.json'
IDS=('official-themes','advanced','admin','cat-art')

def filename(module):return 'module-'+module+('.apk' if module in ('advanced','admin') else '.acmpack')
def required(version):return tuple(map(int,version.split('.'))) >= (1,0,6)

def validate_index(index):
    if (index.get('offlineBundleVersion')!=1 or index.get('schemaVersion')!=1
        or index.get('distribution') not in ('release','preview') or type(index.get('versionCode')) is not int
        or not 0<index['versionCode']<=2100000000 or not re.fullmatch(r'\d+\.\d+\.\d+',index.get('versionName',''))):raise ValueError('Invalid offline catalog identity')
    preview=index['distribution']=='preview';tag=index.get('previewTag','')
    if (preview and not re.fullmatch('v'+re.escape(index['versionName'])+r'-preview\.[1-9][0-9]*',tag)) or (not preview and tag):raise ValueError('Offline preview scope differs')
    rows=index.get('modules',[])
    if len(rows)!=4 or {r.get('id') for r in rows}!=set(IDS):raise ValueError('Exactly four offline modules required')
    for row in rows:
        native=row['id'] in ('advanced','admin')
        if (row.get('kind')!=('native' if native else 'assets') or type(row.get('sizeBytes')) is not int
            or not 0<row['sizeBytes']<=16*1024*1024 or not re.fullmatch('[0-9a-f]{64}',row.get('sha256',''))):raise ValueError('Invalid offline module metadata')
    return index

def verify(apk,expected=None):
    with ZipFile(apk) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)):raise ValueError('Duplicate APK ZIP entries')
        if INDEX not in names:
            if expected is not None:raise ValueError('Complete offline APK required')
            if any(n.lower().endswith('.apk') for n in names):raise ValueError('Unexpected embedded APK')
            return None
        entry=archive.getinfo(INDEX)
        if entry.file_size>65536:raise ValueError('Offline catalog exceeds limit')
        index=validate_index(json.loads(archive.read(entry)))
        allowed={INDEX}|{PREFIX+filename(module) for module in IDS}
        if {n for n in names if n.startswith(PREFIX)}!=allowed:raise ValueError('Missing/unknown embedded modules')
        if any(n.lower().endswith('.apk') and n not in allowed for n in names):raise ValueError('Unrelated APK embedded')
        if expected is not None:
            for key in ('versionName','versionCode','distribution'):
                if index[key]!=expected[key]:raise ValueError('Embedded module '+key+' differs from APK')
            if index.get('previewTag','')!=expected.get('previewTag',''):raise ValueError('Embedded preview revision differs')
        for row in index['modules']:
            item=archive.getinfo(PREFIX+filename(row['id']))
            if item.file_size!=row['sizeBytes']:raise ValueError('Embedded module size differs')
            digest=hashlib.sha256()
            with archive.open(item) as stream:
                for block in iter(lambda:stream.read(65536),b''):digest.update(block)
            if digest.hexdigest()!=row['sha256']:raise ValueError('Embedded module hash differs')
        return index

def embed(apk,catalog,modules,output):
    index=validate_index(catalog)
    with ZipFile(apk) as source,ZipFile(output,'w') as target:
        seen=set()
        for entry in source.infolist():
            name=entry.filename
            if name in seen:raise ValueError('Duplicate base APK entry')
            seen.add(name)
            if name.startswith(PREFIX):raise ValueError('Input is already a complete bundle')
            if name.lower().endswith('.apk'):raise ValueError('Unrelated embedded APK')
            if name=='META-INF/MANIFEST.MF' or re.fullmatch(r'META-INF/[^/]+\.(SF|RSA|DSA|EC)',name,re.I):continue
            target.writestr(entry,source.read(entry))
        target.writestr(INDEX,(json.dumps(index,ensure_ascii=False,indent=2)+'\n').encode(),compress_type=ZIP_STORED)
        for row in index['modules']:
            file=Path(modules)/filename(row['id'])
            if file.stat().st_size!=row['sizeBytes'] or hashlib.sha256(file.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Module differs from verified catalog')
            target.write(file,PREFIX+file.name,compress_type=ZIP_STORED)
    verify(output,index)

def command(*args):
    result=subprocess.run(list(map(str,args)),capture_output=True)
    if result.returncode:raise RuntimeError('Offline packaging tool failed: '+Path(args[0]).name)
    return result.stdout.decode('utf-8','replace')

def build(args):
    from create_update_manifest import parse_badging,signer_digest
    from create_module_assets import verify_jar
    apk=Path(args.apk);folder=Path(args.directory);output=Path(args.output_apk)
    if output.resolve()==apk.resolve():raise ValueError('Do not overwrite the Gradle build artifact')
    output.parent.mkdir(parents=True,exist_ok=True)
    metadata=parse_badging(command(args.aapt,'dump','badging',apk))
    index=json.loads((folder/'modules.json').read_text(encoding='utf-8'))
    if index['versionName']!=metadata['versionName'] or index['versionCode']!=metadata['versionCode']:raise ValueError('Compiled base and splits differ')
    index.update(offlineBundleVersion=1,distribution=args.channel)
    if args.channel=='release':index.pop('previewTag',None)
    validate_index(index)
    for module in IDS:verify_jar(folder/filename(module),args.jarsigner,args.keytool,args.certificate)
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        raw=Path(temporary)/'offline-unsigned.apk';aligned=Path(temporary)/'offline-aligned.apk';signed=Path(temporary)/'offline-signed.apk'
        embed(apk,index,folder,raw)
        command(args.zipalign,'-f','4',raw,aligned)
        command(args.apksigner,'sign','--ks',args.keystore,'--ks-key-alias',os.environ['ANDROID_KEY_ALIAS'],'--ks-pass','env:ANDROID_KEYSTORE_PASSWORD','--key-pass','env:ANDROID_KEY_PASSWORD','--v1-signing-enabled','true','--out',signed,aligned)
        signer_digest(command(args.apksigner,'verify','--verbose','--print-certs',signed),args.certificate)
        if parse_badging(command(args.aapt,'dump','badging',signed))!=metadata:raise ValueError('APK metadata changed during packaging')
        verify(signed,index);command(args.zipalign,'-c','4',signed)
        os.replace(signed,output)
    print('Complete offline APK verified: '+str(output.stat().st_size)+' bytes; four signed modules embedded')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('apk','output-apk','directory','aapt','apksigner','zipalign','keystore','jarsigner','keytool','certificate'):parser.add_argument('--'+flag,required=True)
    parser.add_argument('--channel',choices=('release','preview'),required=True)
    build(parser.parse_args())
if __name__=='__main__':main()
