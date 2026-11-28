"""Build bundled annotation fonts from Google Fonts sources downloaded into a directory.

Build-only dependencies: fonttools[woff]. Runtime only needs Pillow.
Usage: python -m scripts.prepare_canvas_fonts PATH_TO_SOURCES
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import sys
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools import subset

DEST = Path(__file__).resolve().parents[1] / 'src/web/static/fonts'


def main():
    source = Path(sys.argv[1]); DEST.mkdir(exist_ok=True)
    names = ['noto-sans-sc', 'noto-serif-sc', 'ma-shan-zheng']
    checksums = []; coverage = {}
    for name in names:
        original = source / (name + '.ttf')
        font = TTFont(original)
        if 'fvar' in font:
            instantiateVariableFont(font, {'wght': 400}, inplace=True)
        options = subset.Options(); options.hinting = False
        sub = subset.Subsetter(options=options); sub.populate(unicodes=range(0x20, 0x10000)); sub.subset(font)
        coverage[name + '.ttf'] = list(font.getBestCmap())
        font.save(DEST / (name + '.ttf'))
        font.flavor = 'woff2'; font.save(DEST / (name + '.woff2'))
        shutil.copyfile(source / (name + '-OFL.txt'), DEST / (name + '-OFL.txt'))
        checksums.append(f'{name}: source SHA256 {hashlib.sha256(original.read_bytes()).hexdigest()}')
        print(name, 'built', flush=True)
    mono = Path('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf')
    shutil.copyfile(mono, DEST / 'dejavu-mono.ttf')
    font = TTFont(mono); font.flavor = 'woff2'; font.save(DEST / 'dejavu-mono.woff2')
    coverage['dejavu-mono.ttf'] = list(font.getBestCmap())
    (DEST / 'coverage.json').write_text(json.dumps(coverage, separators=(',', ':')))
    license_path = Path('/usr/share/doc/fonts-dejavu-core/copyright')
    if license_path.is_file(): shutil.copyfile(license_path, DEST / 'dejavu-LICENSE.txt')
    (DEST / 'README.txt').write_text('Canvas annotation fonts; downloaded 2026-11-03.\n'
        'Google Fonts sources (SIL Open Font License; license files included):\n'
        'https://github.com/google/fonts/tree/main/ofl/notosanssc\n'
        'https://github.com/google/fonts/tree/main/ofl/notoserifsc\n'
        'https://github.com/google/fonts/tree/main/ofl/mashanzheng\n'
        'Noto variable fonts instantiated at weight 400; subsets retain supported BMP characters.\n'
        'DejaVu Sans Mono comes from the system package; license included.\n'
        'TTF files are used by Pillow, WOFF2 files by the browser.\n' + '\n'.join(checksums) + '\n')

if __name__ == '__main__': main()
