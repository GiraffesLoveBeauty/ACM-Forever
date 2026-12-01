"""Compile the repository's original official theme components for the offline Android layer."""
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import argparse
import tempfile
from theme_renderer_sources import frozen_styles, source_bytes

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir', type=Path, help='Separate build output for verification without modifying the bundled module')
args = parser.parse_args()
vite = root / 'feat/web/node_modules/vite/bin/vite.js'
if not vite.is_file():
    raise SystemExit('First run: pnpm --dir feat/web install --frozen-lockfile')
output = (args.output_dir or root / 'Android_APP/module-resources/official-themes/payload/themes/renderer').resolve()
frozen = frozen_styles()
# Only the App renderer uses these archived originals. Vue and all other source
# components still come from the repository; the live website is never restored.
with tempfile.TemporaryDirectory(prefix='acm-theme-styles-') as temp:
    folder = Path(temp)
    aliases = []
    for name, raw in frozen.items():
        file = folder / Path(name).name
        file.write_bytes(raw)
        aliases.append({'find':'../../'+name, 'replacement':file.as_posix()})
    for name in ('fonts/fusion-pixel/fusion-pixel-12px-proportional-zh_hans.otf.woff2','minecraft/dirt.svg'):
        target = folder / 'assets' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root/'feat/web/src/assets'/name, target)
    config = folder / 'vite.config.mjs'
    config.write_text('import base from '+json.dumps((root/'Android_APP/theme-renderer/vite.config.mjs').as_uri())+';\n'
        +'export default {...base,resolve:{...base.resolve,alias:['
        +','.join(json.dumps(item) for item in aliases)+',...base.resolve.alias]},'
        +'build:{...base.build,outDir:'+json.dumps(output.as_posix())+'}};\n',encoding='utf-8')
    subprocess.run(['node', str(vite), 'build', '--config', str(config)], cwd=root, check=True)
sources = list((root / 'Android_APP/theme-renderer').glob('*'))
sources += list((root / 'feat/web/src/components').glob('*Art.vue'))
sources += [root / f'feat/web/src/components/Minecraft{x}.vue' for x in ('Podium', 'Journey')]
sources += list((root / 'feat/web/src').glob('*theme.css'))
sources += [root / name for name in frozen]
sources += [root / 'feat/web/src/lib/theme-colors.js', root / 'feat/web/src/lib/design-template.js', root / 'feat/web/src/style.css', root / 'feat/web/pnpm-lock.yaml']
sources += [root / ('feat/api/acm_api/public/assets/' + name) for name in ('app.css','forum-graph.css','community-art.css','endfield-theme.css','hero-halftone.svg')]
sources += list((root / 'feat/web/src/assets/minecraft').glob('*'))
sources += list((root / 'feat/web/src/assets/fonts/fusion-pixel').rglob('*'))
def fingerprint(path):
    data = source_bytes(path.relative_to(root).as_posix(), frozen)
    if path.suffix.lower() in {'.vue', '.css', '.js', '.mjs', '.html', '.svg', '.yaml', '.txt', '.md', '.json'}:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()

hashes = {p.relative_to(root).as_posix():fingerprint(p) for p in sorted(set(sources)) if p.is_file() or p.relative_to(root).as_posix() in frozen}
(output / 'sources.json').write_text(json.dumps({'version':1,'textLineEndings':'LF','sources':hashes},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
licenses = output / 'licenses'
licenses.mkdir(exist_ok=True)
for name, source in [('fusion-pixel-OFL.txt',root / 'feat/web/src/assets/fonts/fusion-pixel/OFL.txt'),('vue-LICENSE.txt',root / 'feat/web/node_modules/vue/LICENSE')]:
    (licenses / name).write_bytes(source.read_bytes())
print(f'Bundled {len(hashes)} source fingerprints and font/Vue licenses; no artwork was redrawn.')

shutil.copytree(root / 'feat/web/src/assets/fonts/fusion-pixel', licenses / 'fusion-pixel', ignore=shutil.ignore_patterns('*.woff2'), dirs_exist_ok=True)
