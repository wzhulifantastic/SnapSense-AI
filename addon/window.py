import json
import re
import os
from time import monotonic
from .version import VERSION
from collections import deque
from aqt.qt import QTimer
from .picker import Picker
from . import vision, history as journal
from html import escape
from pathlib import Path
from secrets import token_hex
from aqt import mw
from aqt.operations import CollectionOp
from aqt.qt import QApplication, QDialog, QVBoxLayout, Qt, QBuffer, QIODevice, QEvent
from aqt.qt import QColor, QPainter, QPainterPath, QPen, QRectF, QImage, QFileDialog
from aqt.webview import AnkiWebView
from .backend import NativeBackend, add_draft

_EDIT_KEYS = frozenset({
    Qt.Key.Key_Backspace,
    Qt.Key.Key_Delete,
    Qt.Key.Key_Left,
    Qt.Key.Key_Right,
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_Home,
    Qt.Key.Key_End,
    Qt.Key.Key_PageUp,
    Qt.Key.Key_PageDown,
})

ROOT = Path(__file__).parent
PACKAGE = __name__.split('.')[0]
mw.addonManager.setWebExports(PACKAGE, r'preview/shot-[a-f0-9]{32}\.jpg$')


def marked_copy(original, marks):
    if not marks:
        return original
    image = original.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(1)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for mark in marks:
            tool, points = mark['tool'], mark['points']
            highlight = tool == 'highlight'
            color = QColor(255,225,32,105) if highlight else QColor(245,57,76)
            pen = QPen(color)
            pen.setWidthF(18 if highlight else 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            x, y = points[0]
            if tool == 'rect':
                a, b = points[-1]
                painter.drawRect(QRectF(x, y, a-x, b-y).normalized())
            else:
                path = QPainterPath()
                path.moveTo(x, y)
                for point in points[1:]:
                    path.lineTo(*point)
                painter.drawPath(path)
    finally:
        painter.end()
    return image


def clear_stale_previews():
    directory = ROOT / 'preview'
    try:
        # Skip symbolic links and Windows junctions. Only remove our generated names.
        if getattr(directory.lstat(), 'st_file_attributes', 0) & 0x400 or directory.is_symlink():
            return
        for path in directory.iterdir():
            if re.fullmatch(r'shot-[a-f0-9]{32}\.jpg', path.name):
                try:
                    if not path.is_symlink() and path.is_file():
                        path.unlink()
                except OSError:
                    pass
    except OSError:
        pass


class ScreenshotWindow(QDialog):
    def __init__(self):
        super().__init__()
        flags = Qt.WindowType
        self.setWindowFlags(flags.Window | flags.WindowMinMaxButtonsHint | flags.WindowCloseButtonHint | flags.WindowSystemMenuHint | flags.WindowTitleHint)
        self.setWindowTitle('SnapSense AI · 截图制卡')
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        area = self.screen().availableGeometry()
        self.resize(min(1200, int(area.width()*.9)), min(800, int(area.height()*.85)))
        clear_stale_previews()
        self.backend = NativeBackend()
        self.profile = self.backend.profile()
        self.preview = self.original = None
        self.busy = False
        self.web = AnkiWebView(self, title='SnapSense AI · 截图制卡')
        self._web_proxy = None
        self.web.installEventFilter(self)
        self.web.loadFinished.connect(self._bind_web_filter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.web)
        self.web.set_bridge_command(self.bridge, self)
        self.queue = deque()
        self.skipped = 0
        self.picker = None
        self.listening = False
        self.clip = QApplication.clipboard()
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.grab_desktop)
        self.clip.dataChanged.connect(self.changed)
        self.render()

    def _bind_web_filter(self, *_):
        if self.web is None:
            return
        proxy = self.web.focusProxy()
        if proxy is not None and proxy is not self._web_proxy:
            proxy.installEventFilter(self)
            self._web_proxy = proxy

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ShortcutOverride:
            mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            allowed_mods = (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.ShiftModifier,
                Qt.KeyboardModifier.ControlModifier,
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
            )
            if event.key() in _EDIT_KEYS and mods in allowed_mods:
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        ):
            event.ignore()
            return
        super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._bind_web_filter()
        if self.web is not None:
            self.web.setFocus()

    def render(self):
        page = (ROOT/'editor.html').read_text(encoding='utf8')
        try:
            data = self.backend.snapshot()
            decks, models = data['decks'], data['models']
            prefs = data.get('prefs') or {}
            info = f'{len(decks)} 个牌组 · {len(models)} 种笔记类型'
            if not decks or not models:
                info += '，请检查当前档案后重开窗口。'
        except Exception as exc:
            decks, models, prefs = [], [], {}
            info = f'读取失败，请检查 Anki 档案并重开窗口。{exc}'

        def options(names, selected):
            rows = ['<option value="">请选择</option>']
            for name in names:
                label = escape(name)
                state = ' selected' if name == selected else ''
                rows.append(f'<option value="{label}"{state}>{label}</option>')
            return ''.join(rows)

        from string import Template
        page = Template(page).substitute(version=VERSION, profile=escape(self.profile), info=escape(info),
            providerPath=escape(str(vision.PROFILE)), settingsPath=escape(str(ROOT / 'meta.json')),
            decks=options(decks, prefs.get('deck')), models=options(models, prefs.get('model')))
        library = (ROOT/'markdown-it.min.js').read_text(encoding='utf8')
        library += '\n;' + (ROOT/'Sortable.min.js').read_text(encoding='utf8')
        self.web.stdHtml('<script>'+library+'\n</script>'+page, default_css=False)
        self._bind_web_filter()

    def clear_image(self):
        if self.preview:
            try:
                self.preview.unlink(missing_ok=True)
            except OSError:
                pass
        self.preview = self.original = None

    def notify(self, message='', **data):
        if self.web is not None:
            state = dict(count=len(self.queue), skipped=self.skipped, message=message, **data)
            self.web.eval('window.receiveShot(' + json.dumps(state) + ')')

    def changed(self):
        if self.web is None or not self.listening:
            return
        try:
            mime = self.clip.mimeData()
            if mime and mime.hasImage():
                self.enqueue(self.clip.image())
        except Exception as exc:
            self.notify(str(exc))

    def enqueue(self, image):
        if image.isNull():
            raise ValueError('剪贴板里没有图片，请先复制截图。')
        if len(self.queue) >= 5:
            self.skipped += 1
            self.notify('队列已满，已跳过新图片。')
            return
        self.queue.append(image)
        if self.original is None and not self.busy:
            self.advance()
        else:
            self.notify()

    def advance(self):
        self.clear_image()
        while self.queue:
            image = self.queue.popleft()
            try:
                url = self.preview_image(image)
            except Exception as exc:
                self.skipped += 1
                self.notify(str(exc))
                continue
            self.notify(photo=dict(url=url,width=image.width(),height=image.height()))
            return
        self.notify(photo=None)

    def grab_desktop(self):
        try:
            self.picker = Picker(self.mode,self.captured)
            self.picker.show()
        except Exception as exc:
            if self.picker:
                self.picker.finish(None,str(exc))
            else:
                self.captured(None,str(exc))

    def captured(self,image,error=''):
        self.picker = None
        if self.web is None:
            return
        self.restoreGeometry(self.home_geometry)
        self.show()
        self.restoreGeometry(self.home_geometry)
        self.raise_()
        self.activateWindow()
        self._bind_web_filter()
        self.web.setFocus()
        if image is None:
            self.notify(error or '已取消截图')
        else:
            try:
                self.enqueue(image)
            except Exception as exc:
                self.notify(str(exc))

    def preview_image(self, image):
        path = ROOT/'preview'/('shot-' + token_hex(16) + '.jpg')
        path.parent.mkdir(exist_ok=True)
        thumb = image
        if max(image.width(), image.height()) > 1400:
            thumb = image.scaled(1400,1400,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
        if not thumb.save(str(path), 'JPEG', 88):
            raise ValueError('无法生成预览，请检查插件目录权限。')
        self.clear_image()
        self.preview, self.original = path, image
        return f'/_addons/{PACKAGE}/preview/{path.name}'

    def bridge(self, command):
        if not isinstance(command, str) or not command.startswith('shot:'):
            return None
        try:
            msg = json.loads(command[5:])
            seq = msg.pop('seq')
            if type(seq) is not int:
                return None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        if msg.get('action') == 'ai':
            try:
                self.start_ai(msg, seq)
                return
            except Exception as exc:
                reply = dict(error=str(exc))
        else:
            reply = self.dispatch(msg)
        if self.web is not None:
            self.web.eval(f'window.shotReply({seq}, {json.dumps(reply)})')
        return None

    def prompts(self):
        defaults = json.loads((ROOT/'config.json').read_text('utf8'))['prompts']
        config = mw.addonManager.getConfig(PACKAGE) or {}
        prefs = defaults | config.get('prompts', {})
        # Read old prompt formats without changing saved user preferences.
        text = prefs['extract'].strip()
        suffix = prefs.get('json_rule') or vision.JSON_RULE
        if text.endswith(suffix):
            text = text[:-len(suffix)].rstrip()
        if text == vision.LEGACY_EXTRACT or text == vision.V1_DEFAULT:
            text = defaults['extract']
        prefs.update(extract=text, json_rule='')
        return prefs

    def start_ai(self, msg, seq):
        if self.busy or self.profile != self.backend.profile() or not mw.col:
            raise ValueError('当前任务尚未完成或档案已切换')
        kind = msg['kind']
        text, image = '', None
        history = msg.get('history', []) if kind == 'ask' else []
        if kind == 'models':
            settings = vision.service(msg)
        else:
            url,model,key = vision.load()
            if not url or not model:
                if kind == 'extract' and msg.get('auto'):
                    reply = dict(unconfigured=True, error='未配置 AI 服务，可直接保存已填内容。')
                    self.web.eval(f'window.shotReply({seq}, {json.dumps(reply)})')
                    return
                raise ValueError('请先在 AI 服务中配置地址和模型。')
            settings = vision.base_url(url),model,key
            if kind == 'extract':
                current = self.backend.mapping(msg['model'])
                if not current['saved'] or current['mapping'] != msg['mapping'] or msg['deck'] not in self.backend.decks():
                    raise ValueError('请先确认并保存制卡设置。')
            text = vision.prompt(msg,self.prompts())
            if kind == 'extract' or msg['attach']:
                image = self.marked(msg)
        prefs = mw.addonManager.getConfig(PACKAGE) or {}
        archive = bool(prefs.get('archive_ai_images', False))
        started = monotonic()
        def done(job):
            self.busy = False
            active = self.web is not None and self.profile == self.backend.profile()
            try:
                result = job.result()
            except Exception:
                result = dict(attempted=True, error='请求失败，请检查 Anki 网络组件与服务配置。')
            result['elapsed'] = round(monotonic()-started, 2)
            if active and kind == 'extract':
                try:
                    current = self.backend.mapping(msg['model'])
                    if not current['saved'] or current['mapping'] != msg['mapping'] or not self.preview or msg['url'] != f'/_addons/{PACKAGE}/preview/{self.preview.name}':
                        raise ValueError()
                except Exception:
                    result.update(stale=True,error='截图或字段已变化，已忽略旧结果。请重新确认设置。')
            if kind in ('ask', 'extract'):
                journal.describe(result, msg)
                thumbnail = result.pop('thumbnail', None)
                try:
                    result = journal.redact(result, settings[2])
                    if prefs.get('persist_ai_logs', True):
                        journal.append(result)
                    else:
                        result['sessionOnly'] = True
                except (OSError, ValueError, RecursionError):
                    result['logError'] = '日志未保存，请检查磁盘空间和权限。'
                if thumbnail:
                    result['thumbnail'] = thumbnail
            if not active:
                return
            self.web.eval(f'window.shotReply({seq}, {json.dumps(result)})')
            if self.original is None and self.queue:
                self.advance()
        self.busy = True
        try:
            mw.taskman.run_in_background(lambda: vision.run(settings,kind,text,image,history,archive),done)
        except Exception:
            self.busy = False
            raise

    def dispatch(self, msg):
        try:
            if not self.web or self.busy or self.profile != self.backend.profile() or not mw.col:
                raise ValueError('正在写入或档案已切换，请稍后重试。')
            action = msg['action']
            if action == 'archivePrefs':
                config = mw.addonManager.getConfig(PACKAGE) or {}
                if type(msg.get('enabled')) is bool:
                    config['archive_ai_images'] = msg['enabled']
                    mw.addonManager.writeConfig(PACKAGE,config)
                if type(msg.get('persist')) is bool:
                    config['persist_ai_logs'] = msg['persist']
                    mw.addonManager.writeConfig(PACKAGE,config)
                return dict(persist=config.get('persist_ai_logs',True),enabled=bool(config.get('archive_ai_images',False)),folder=str(vision.ARCHIVE),**journal.status())
            if action == 'history':
                return dict(entries=journal.load(),**journal.status())
            if action in ('openFolder', 'clearData'):
                folder = {'logs':journal.LOG_DIR, 'shots':vision.ARCHIVE}[msg['which']]
                if action == 'clearData':
                    if msg.get('confirmed') is not True:
                        raise ValueError('请确认删除。')
                    result = journal.clear(msg['which'])
                    return dict(**result,**journal.status())
                folder.mkdir(parents=True, exist_ok=True)
                os.startfile(str(folder))
                return dict(ok=True)
            if action == 'preferences':
                base,model,key = vision.load()
                return dict(base=base, model=model, stored=bool(key), prompts=self.prompts(), defaultRule=vision.JSON_RULE)
            if action == 'resetService':
                vision.clear_service()
                return dict(ok=True)
            if action == 'provider':
                vision.save_service(msg)
                return dict(ok=True)
            if action == 'prompts':
                config = mw.addonManager.getConfig(PACKAGE) or {}
                config.setdefault('prompts', {}).update(msg['prompts'])
                mw.addonManager.writeConfig(PACKAGE,config)
                return dict(ok=True)
            if action == 'fields':
                return self.backend.mapping(msg['model'])
            if action == 'listen':
                self.listening = bool(msg['enabled'])
                return dict(ok=True)
            if action == 'capture':
                if self.delay.isActive() or self.picker or len(self.queue) >= 5:
                    raise ValueError('正在截图或队列已满。')
                self.mode = msg['mode']
                self.home_geometry = self.saveGeometry()
                self.hide()
                self.delay.start(250)
                return dict(ok=True)
            if action == 'export':
                image = self.marked(msg)
                name, _ = QFileDialog.getSaveFileName(self, '另存标注图', 'anki-shot.png', 'PNG (*.png)')
                if name:
                    if not name.lower().endswith('.png'):
                        raise ValueError('请使用 .png 后缀。')
                    if not image.save(name, 'PNG'):
                        raise ValueError('保存失败，请检查目录权限。')
                return dict(saved=bool(name))
            if action == 'remove':
                self.advance()
            elif action == 'config':
                self.backend.configure(msg['deck'],msg['model'],msg['mapping'])
            elif action == 'save':
                self.write(msg)
            else:
                raise ValueError('未知操作')
            return dict(ok=True)
        except Exception as exc:
            return dict(error=str(exc))

    def marked(self, msg):
        if not self.preview or msg.get('url') != f'/_addons/{PACKAGE}/preview/{self.preview.name}':
            raise ValueError('截图已变化，请重新确认。')
        return marked_copy(self.original, msg['marks'])

    def write(self, msg):
        deck, model = msg['deck'], msg['model']
        settings = self.backend.mapping(model)
        mapping = settings['mapping']
        if not settings['saved'] or msg['mapping'] != mapping:
            raise ValueError('请先保存字段设置。')
        jpeg = None
        if not self.original or not self.preview or msg.get('url') != f'/_addons/{PACKAGE}/preview/{self.preview.name}':
            raise ValueError('请先添加当前截图。')
        if any(row['source'] == 'screenshot' for row in mapping):
            image = self.marked(msg)
            if max(image.width(),image.height()) > 1600:
                image = image.scaled(1600,1600,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if not image.save(buf, 'JPEG', 85):
                raise ValueError('图片编码失败。')
            jpeg = bytes(buf.data())
        values = msg['values']
        collection = mw.col
        ids = []
        def operation(col):
            if col is not collection:
                raise ValueError('档案已切换，请重新打开。')
            changes, nid = add_draft(col,deck,model,mapping,values,jpeg)
            ids.append(str(nid))
            return changes
        def finish(ok, message):
            self.busy = False
            if self.web is not None:
                self.web.eval('window.finishWrite(' + json.dumps(ok) + ',' + json.dumps(message) + ')')
                if ok or self.original is None:
                    self.advance()
        self.busy = True
        try:
            CollectionOp(parent=mw, op=operation).success(lambda _: finish(True, '已写入 · nid:' + ids[0])).failure(lambda e: finish(False,str(e))).run_in_background()
        except Exception:
            self.busy = False
            raise

    def done(self, result):
        self.delay.stop()
        self.clip.dataChanged.disconnect(self.changed)
        if self.picker:
            self.picker.callback = None
            self.picker.finish()
        self.queue.clear()
        self.clear_image()
        if self.web is not None:
            self.web.cleanup()
            self.web = None
        self._web_proxy = None
        super().done(result)
