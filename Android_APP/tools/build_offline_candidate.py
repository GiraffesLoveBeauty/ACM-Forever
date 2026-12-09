"""Build a local/CI complete APK without claiming independent review or publishing.

Run Gradle for the selected variant and both native features first. Production
publication still uses create_update_manifest.py and its mandatory review gate.
"""
import argparse
import json
from pathlib import Path
import re
from types import SimpleNamespace

import create_module_assets
import create_update_manifest
import offline_bundle


def build(args):
    app=Path(args.app_root)
    apk=app/'app/build/outputs/apk'/args.variant/f'app-{args.variant}.apk'
    badging=offline_bundle.command(args.aapt,'dump','badging',apk)
    metadata=create_update_manifest.parse_badging(badging)
    signed=offline_bundle.command(args.apksigner,'verify','--verbose','--print-certs',apk)
    hashes=re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F]{64})\s*$',signed,re.M)
    if len(hashes)!=1:raise ValueError('Candidate must have exactly one signing certificate')
    certificate=create_update_manifest.signer_digest(signed,hashes[0])
    channel='preview' if args.variant=='preview' else 'release'
    history=json.loads((app/'app/src/main/assets/releases/history.json').read_text(encoding='utf-8'))
    create_update_manifest.bundled_history(apk,history)
    tag='v'+metadata['versionName']+('-preview.'+str(args.preview_revision) if channel=='preview' else '')
    manifest=create_update_manifest.manifest_for(apk,metadata,history,tag=tag,
        repository='GiraffesLoveBeauty/ACM-Forever',server='https://github.com',notes='',channel=channel,certificate=certificate)
    folder=Path(args.output_dir);folder.mkdir(parents=True,exist_ok=True)
    (folder/'update.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    create_module_assets.build(SimpleNamespace(output_dir=str(folder),app_root=str(app),resources=args.resources,
        repository='GiraffesLoveBeauty/ACM-Forever',keystore=args.keystore,jarsigner=args.jarsigner,keytool=args.keytool,
        aapt=args.aapt,apksigner=args.apksigner,channel=args.variant,module_build='I'))
    output=folder/('candidate-'+args.variant+'.apk')
    offline_bundle.build(SimpleNamespace(apk=str(apk),output_apk=str(output),directory=str(folder),channel=channel,
        aapt=args.aapt,apksigner=args.apksigner,zipalign=args.zipalign,keystore=args.keystore,
        jarsigner=args.jarsigner,keytool=args.keytool,certificate=certificate))
    # This is deliberately not a publishable release directory/manifest.
    (folder/'update.json').unlink()
    (folder/'CANDIDATE.txt').write_text('Local development candidate; not independently reviewed. Do not publish.\n',encoding='utf-8')
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('app-root','resources','output-dir','aapt','apksigner','zipalign','keystore','jarsigner','keytool'):
        parser.add_argument('--'+flag,required=True)
    parser.add_argument('--variant',choices=('debug','release','preview'),default='debug')
    parser.add_argument('--preview-revision',type=int,default=1)
    build(parser.parse_args())
