"""Read the four published CSS inputs retired by the Web redesign, without changing Web."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
FROZEN_STYLES = {
    'feat/web/src/' + name for name in
    ('style.css', 'phase-theme.css', 'angel-city-theme.css', 'minecraft-theme.css')
}


def frozen_styles():
    folder = ROOT / 'Android_APP/theme-renderer'
    manifest = json.loads((folder / 'legacy-web-styles.json').read_text(encoding='utf-8'))
    if (manifest.get('version') != 1 or manifest.get('sourceCommit') != 'c97f71bba55b10e7bb0a0d26f03900ef06ee6d16'
            or set(manifest.get('sources', {})) != FROZEN_STYLES):
        raise ValueError('Unexpected official theme source snapshot')
    result = {}
    with ZipFile(folder / 'legacy-web-styles.zip') as archive:
        if len(archive.infolist()) != 4 or set(archive.namelist()) != {Path(name).name for name in FROZEN_STYLES}:
            raise ValueError('Unexpected archived stylesheet entries')
        for name, expected in manifest['sources'].items():
            entry = archive.getinfo(Path(name).name)
            if entry.file_size > 128 * 1024:
                raise ValueError('Archived stylesheet exceeds size limit')
            raw = archive.read(entry)
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError('Archived original stylesheet changed: ' + name)
            result[name] = raw
    return result


def source_bytes(name, frozen=None):
    if name in FROZEN_STYLES:
        return (frozen if frozen is not None else frozen_styles())[name]
    return (ROOT / name).read_bytes()
