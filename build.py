"""Build the Anki add-on with Python 3.10+ and the standard library."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from runpy import run_path

ROOT = Path(__file__).resolve().parent
FILES = "manifest.json config.json __init__.py backend.py window.py editor.html picker.py vision.py history.py markdown-it.min.js markdown-it.LICENSE Sortable.min.js Sortable.LICENSE field_config.py version.py".split()


def build():
    version = run_path(str(ROOT / 'addon' / 'version.py'))['VERSION']
    out = ROOT / 'dist' / f'SnapSense-AI-v{version}.ankiaddon'
    out.parent.mkdir(exist_ok=True)
    with ZipFile(out, 'w', ZIP_DEFLATED) as package:
        for name in FILES:
            package.write(ROOT / 'addon' / name, name)
        package.write(ROOT / 'LICENSE', 'LICENSE')
    digest = sha256(out.read_bytes()).hexdigest()
    out.with_suffix('.sha256').write_text(f'{digest}  {out.name}\n', encoding='ascii')
    print(out, out.stat().st_size, digest)


if __name__ == '__main__':
    build()
