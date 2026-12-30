"""SnapSense AI entry point. Defer platform-specific imports until use."""
import sys
import re
from aqt import gui_hooks, mw
from aqt.qt import QAction
from aqt.utils import showInfo

_window = None
_action = None


def clear_window(*_):
    global _window
    _window = None


def close_window(*_):
    if _window is not None:
        _window.close()


def show_window():
    global _window
    if mw.col is None:
        return
    if sys.platform != 'win32':
        showInfo('SnapSense AI 仅支持 Windows 桌面版 Anki。')
        return
    from aqt import appVersion as version
    try:
        from PyQt6.QtCore import qVersion
    except ImportError:
        showInfo('SnapSense AI 需要 Qt 6 版 Anki。')
        return
    release = re.match(r'(\d+)\.(\d+)', str(version))
    if (sys.version_info < (3, 10) or not qVersion().startswith('6.')
            or (release and tuple(map(int, release.groups())) < (23, 10))):
        showInfo('请使用 Windows 版 Anki 23.10 或更新版本，需 Qt 6 和内置 Python 3.10+。')
        return
    if _window is None:
        from .window import ScreenshotWindow
        _window = ScreenshotWindow()
        _window.finished.connect(clear_window)
    if _window.isMinimized():
        _window.showNormal()
    else:
        _window.show()
    _window.raise_()
    _window.activateWindow()


def _setup():
    global _action
    if _action is not None or mw is None:
        return
    if getattr(mw, '_snapsense_ai_action', None) is not None:
        return
    _action = QAction("SnapSense AI · 截图制卡...", mw)
    mw._snapsense_ai_action = _action
    _action.triggered.connect(show_window)
    mw.form.menuTools.addAction(_action)
    gui_hooks.profile_will_close.append(close_window)


_setup()
