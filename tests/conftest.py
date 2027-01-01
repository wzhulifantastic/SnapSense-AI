"""Test harness setup so addon submodules can be imported without Anki's aqt."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON_DIR = ROOT / 'addon'


def _install_addon_package():
    if 'addon' not in sys.modules:
        pkg = types.ModuleType('addon')
        pkg.__path__ = [str(ADDON_DIR)]
        pkg.__package__ = 'addon'
        sys.modules['addon'] = pkg


_install_addon_package()
