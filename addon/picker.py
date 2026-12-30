"""Physical Windows coordinates, one Qt overlay per screen."""
import ctypes as c
from ctypes import wintypes as w
from aqt.qt import QApplication, QWidget, Qt, QImage, QPainter, QColor, QPen, QRect


def contains(box, x, y):
    return box[0] <= x < box[2] and box[1] <= y < box[3]


def intersection(a, b):
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def bounds(hwnd, frame=False):
    rect = w.RECT()
    if frame and c.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 9, c.byref(rect), c.sizeof(rect)) == 0:
        return rect.left, rect.top, rect.right, rect.bottom
    if c.windll.user32.GetWindowRect(hwnd, c.byref(rect)):
        return rect.left, rect.top, rect.right, rect.bottom
    return (0, 0, 0, 0)


def windows():
    result = []
    user = c.windll.user32

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def visit(handle, unused):
        hwnd = w.HWND(handle)
        if user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd):
            hidden = w.DWORD()
            c.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, c.byref(hidden), c.sizeof(hidden))
            if not hidden.value:
                result.append((hwnd, bounds(hwnd, frame=True)))
        return True

    user.EnumWindows(visit, 0)
    return result


def child_bounds(hwnd, box, x, y):
    user = c.windll.user32
    child_at = user.ChildWindowFromPointEx
    child_at.restype = w.HWND
    for _ in range(32):
        point = w.POINT(x, y)
        if not user.ScreenToClient(hwnd, c.byref(point)):
            break
        handle = child_at(hwnd, point, 1 | 4)  # skip invisible and transparent
        if not handle or handle == hwnd.value:
            break
        hwnd = w.HWND(handle)
        clipped = intersection(box, bounds(hwnd))
        if not contains(clipped, x, y):
            break
        box = clipped
    return box


def cursor():
    point = w.POINT()
    c.windll.user32.GetCursorPos(c.byref(point))
    return point.x, point.y


class Picker:
    def __init__(self, mode, callback):
        self.mode, self.callback = mode, callback
        self.layers = []
        self.start = None
        self.canceling = False
        self.targets = windows() if mode in ('窗口','控件') else []
        self.frames = []
        self.desktop = QRect()
        for screen in QApplication.screens():
            img = screen.grabWindow(0).toImage()
            if img.isNull():
                raise RuntimeError('无法读取屏幕 ' + screen.name())
            img.setDevicePixelRatio(1)
            rect = QRect(screen.geometry().topLeft(), img.size())
            self.desktop = self.desktop.united(rect)
            self.frames.append((screen, rect, img))

    def show(self):
        if self.mode == '全部屏幕':
            self.finish(self.crop(self.desktop))
            return
        self.update()
        for screen, rect, img in self.frames:
            layer = Layer(self, screen, rect, img)
            self.layers.append(layer)
            layer.show()
        self.layers[-1].activateWindow()

    def crop(self, area):
        for _, rect, img in self.frames:
            if rect.contains(area):
                return img.copy(area.translated(-rect.x(), -rect.y()))
        result = QImage(area.size(), QImage.Format.Format_RGB32)
        if result.isNull():
            raise MemoryError('截图太大')
        result.fill(Qt.GlobalColor.black)
        painter = QPainter(result)
        try:
            for _, rect, img in self.frames:
                painter.drawImage(rect.topLeft()-area.topLeft(), img)
        finally:
            painter.end()
        return result

    def target(self, x, y):
        if self.start:
            a,b = self.start
            if max(abs(x-a),abs(y-b)) >= 4:
                return QRect(min(a,x),min(b,y),abs(x-a),abs(y-b)).intersected(self.desktop)
        for hwnd, box in self.targets:
            if contains(box,x,y):
                if self.mode == '控件':
                    box = child_bounds(hwnd,box,x,y)
                a,b,r,t = box
                return QRect(a,b,r-a,t-b).intersected(self.desktop)
        if self.mode != '区域':
            for _,rect,_ in self.frames:
                if rect.contains(x,y):
                    return rect
        return QRect()

    def update(self):
        self.selection = self.target(*cursor())
        for layer in self.layers:
            layer.update()

    def finish(self, image=None, error=''):
        callback, self.callback = self.callback, None
        for layer in self.layers:
            layer.hide()
            layer.deleteLater()
        self.layers.clear()
        self.frames.clear()
        if callback:
            callback(image,error)


class Layer(QWidget):
    def __init__(self, picker, screen, rect, img):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint | flags.WindowStaysOnTopHint)
        self.picker, self.area, self.img = picker, rect, img
        self.winId()
        self.windowHandle().setScreen(screen)
        self.setGeometry(screen.geometry())
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.drawImage(self.rect(), self.img)
            sel = self.picker.selection
            local = sel.translated(-self.area.x(), -self.area.y())
            p.save()
            p.scale(self.width()/self.area.width(), self.height()/self.area.height())
            p.setPen(QPen(QColor('#00edc4'),3))
            if not local.isEmpty():
                p.drawRect(local.adjusted(1,1,-1,-1))
            p.restore()
            hint = '拖选区域' if self.picker.mode == '区域' else '点击选取' + self.picker.mode + ' 或拖选'
            label = f'  {hint}  ·  {sel.width()} × {sel.height()}  ·  右键取消  '
            box = QRect(14,14,p.fontMetrics().horizontalAdvance(label)+12,34)
            p.fillRect(box,QColor('#18263b'))
            p.setPen(Qt.GlobalColor.white)
            p.drawText(box,Qt.AlignmentFlag.AlignCenter,label)
        finally:
            p.end()

    def mouseMoveEvent(self, event):
        self.picker.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.picker.canceling = True
        elif event.button() == Qt.MouseButton.LeftButton:
            self.picker.start = cursor()

    def mouseReleaseEvent(self, event):
        picker = self.picker
        if picker.canceling:
            if not event.buttons():
                picker.finish()
        elif event.button() == Qt.MouseButton.LeftButton and picker.start:
            picker.update()
            picker.start = None
            area = picker.selection
            if min(area.width(),area.height()) >= 2:
                try:
                    image = picker.crop(area)
                except Exception as exc:
                    picker.finish(None,str(exc))
                    return
                picker.finish(image)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.picker.finish()

    def closeEvent(self, event):
        self.picker.finish()
        event.accept()
