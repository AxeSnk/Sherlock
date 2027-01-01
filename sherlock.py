import ctypes
from ctypes.wintypes import MSG
import subprocess
import sys
import traceback
import winreg
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from engine import inspect_image

USER = ctypes.windll.user32
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
GOLD = QColor("#ebc785")
SIZE = 320


def startup_command():
    if getattr(sys, "frozen", False):
        return subprocess.list2cmdline([sys.executable])
    return subprocess.list2cmdline([str(Path(sys.executable).with_name("pythonw.exe")),
                                    str(Path(__file__).resolve())])


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            return winreg.QueryValueEx(key, "Sherlock")[0] == startup_command()
    except OSError:
        return False


def set_startup(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        if enabled:
            winreg.SetValueEx(key, "Sherlock", 0, winreg.REG_SZ, startup_command())
        elif startup_enabled():
            winreg.DeleteValue(key, "Sherlock")


class Keys(QAbstractNativeEventFilter):
    def __init__(self, lens):
        super().__init__()
        self.lens = lens

    def nativeEventFilter(self, kind, message):
        msg = MSG.from_address(int(message))
        if msg.message == 0x312:  # WM_HOTKEY
            if msg.wParam == 1:
                self.lens.toggle()
            elif msg.wParam == 2:
                self.lens.stop()
            return True, 0
        return False, 0


class Lens(QWidget):
    ready = Signal(int, object)

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        self.pool = ThreadPoolExecutor(1)
        self.ready.connect(self.receive)
        self.follow = QTimer(self, interval=25)
        self.follow.timeout.connect(self.track)
        self.delay = QTimer(self, interval=300, singleShot=True)
        self.delay.setTimerType(Qt.PreciseTimer)
        self.delay.timeout.connect(self.read)
        self.version = 0
        self.pending = None
        self.frame = QPixmap()
        self.content = ("Sherlock", "", [])

    def toggle(self):
        if self.follow.isActive():
            self.stop()
            return
        self.escape = USER.RegisterHotKey(None, 2, 0x4000, 0x1B)
        self.last = None
        self.follow.start()
        self.track()

    def stop(self):
        self.follow.stop()
        self.delay.stop()
        self.version += 1
        USER.UnregisterHotKey(None, 2)
        self.hide()
        self.frame = QPixmap()
        if self.pending:
            self.pending.cancel()

    def track(self):
        if not self.escape and USER.GetAsyncKeyState(0x1B) & 0x8000:
            self.stop()
            return
        point = QCursor.pos()
        screen = QApplication.screenAt(point)
        if screen is None or self.last == point:
            return
        self.last = point
        self.version += 1
        self.content = ("Sherlock", "", [])
        area = screen.geometry()
        local = point - area.topLeft()
        # Keep the lens outside the capture strip, including at screen edges.
        x = max(area.left(), min(point.x() - 160, area.right() - SIZE + 1))
        y = point.y() + 64
        if y + SIZE > area.bottom() + 1:
            y = point.y() - SIZE - 64
        y = max(area.top(), y)
        self.move(x, y)
        if not self.isVisible():
            self.show()
            USER.SetWindowDisplayAffinity(ctypes.c_void_p(int(self.winId())), 0x11)
        self.region = QRect(local.x() - 210, local.y() - 56, 420, 112).intersected(
            QRect(QPoint(), area.size()))
        self.offset = local - self.region.topLeft()
        self.capture(screen)
        self.delay.start()

    def capture(self, screen):
        self.frame = screen.grabWindow(0, *self.region.getRect())
        self.update()

    def read(self):
        screen = QApplication.screenAt(self.last)
        if not screen or QCursor.pos() != self.last:
            return
        self.capture(screen)
        if self.frame.isNull():
            self.content = ("Экран недоступен", "", [])
            return
        img = self.frame.toImage()
        img.setDevicePixelRatio(1)
        img = img.scaledToWidth(img.width() * 2, Qt.SmoothTransformation)
        scale = self.frame.devicePixelRatio() * 2
        if self.pending:
            self.pending.cancel()
        version = self.version
        self.content = ("Читаю…", "", [])
        self.pending = self.pool.submit(inspect_image, img, self.offset.x() * scale,
                                        self.offset.y() * scale)
        self.pending.add_done_callback(lambda f: self.ready.emit(version, f))

    def receive(self, version, future):
        if self.version != version or future.cancelled():
            return
        try:
            self.content = future.result()
        except Exception as exc:
            traceback.print_exc()
            self.content = ("Ошибка", "", ["Нужен английский OCR" if
                            str(exc) == "Нужен английский OCR" else "Проверьте данные"])
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        circle = QPainterPath()
        circle.addEllipse(4, 4, 312, 312)
        p.setClipPath(circle)
        p.fillRect(self.rect(), QColor(17, 23, 33, 245))
        if not self.frame.isNull():
            p.save()
            p.setClipRect(0, 0, SIZE, 148, Qt.IntersectClip)
            p.translate(160, 90)
            p.scale(2, 2)
            p.drawPixmap(-self.offset, self.frame)
            p.restore()
        p.setPen(QPen(GOLD, 2))
        p.drawLine(5, 148, 315, 148)
        for y in (69, 111):
            p.drawLine(160, y - 4, 160, y + 4)
        word, ipa, values = self.content
        rows = [(word, 169, 24, 284, GOLD), (ipa, 196, 16, 270, QColor("#bfc9d7"))]
        for i, value in enumerate(values):
            rows.append((value, 225 + i * 24, 18, [250, 218, 164][i], QColor("#fff9ed")))
        for text, center, size, width, color in rows:
            font = QFont("Segoe UI")
            font.setPixelSize(size)
            font.setBold(size == 24)
            p.setFont(font)
            p.setPen(color)
            text = p.fontMetrics().elidedText(text, Qt.ElideRight, width)
            p.drawText(QRect(0, center - 16, SIZE, 32), Qt.AlignCenter, text)
        p.setClipping(False)
        p.setPen(QPen(QColor("#392f22"), 8))
        p.drawPath(circle)
        p.setPen(QPen(GOLD, 3))
        p.drawPath(circle)
        p.end()


def make_icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#151923"))
    p.setPen(QPen(GOLD, 7))
    p.drawLine(41, 41, 58, 58)
    p.drawEllipse(5, 5, 41, 41)
    p.end()
    return QIcon(pix)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lens = Lens()
    if "--check" in sys.argv:
        try:
            from check import check
            check()
            assert not lens.grab().isNull()
        except Exception:
            Path("sherlock-check.log").write_text(traceback.format_exc(), encoding="utf8")
            return 1
        return 0
    keys = Keys(lens)
    app.installNativeEventFilter(keys)
    tray = QSystemTrayIcon(make_icon())
    tray.setToolTip("Sherlock · Ctrl+Shift+Q")
    menu = QMenu()
    menu.addAction("Показать / скрыть лупу", lens.toggle)
    startup = menu.addAction("Запускать вместе с Windows")
    startup.setCheckable(True)
    startup.setChecked(startup_enabled())

    def change_startup(checked):
        try:
            set_startup(checked)
        except OSError:
            startup.setChecked(startup_enabled())
            QMessageBox.warning(None, "Sherlock", "Не удалось изменить автозагрузку.")

    startup.triggered.connect(change_startup)
    menu.addSeparator()
    menu.addAction("Выход", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: lens.toggle() if reason == QSystemTrayIcon.Trigger else None)
    tray.show()
    if not USER.RegisterHotKey(None, 1, 0x4006, ord("Q")):
        tray.showMessage("Sherlock", "Ctrl+Shift+Q занято. Используйте меню в трее.")
    code = app.exec()
    lens.stop()
    USER.UnregisterHotKey(None, 1)
    lens.pool.shutdown(cancel_futures=True)
    tray.hide()
    return code


if __name__ == "__main__":
    sys.exit(main())
