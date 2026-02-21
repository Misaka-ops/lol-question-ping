"""
LOL 问号 Ping 工具
按住 Ctrl+Alt 并向右滑动鼠标，在屏幕上显示 "?" ping 动画并播放音效。
"""

import sys
import os
import time
import json
import ctypes
import ctypes.wintypes
import threading
import winsound

from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject, QPoint, QPointF
from PyQt5.QtGui import QPainter, QColor, QPen, QIcon, QPixmap
from PyQt5.QtWidgets import QApplication, QWidget, QSystemTrayIcon, QMenu, QActionGroup

# 资源路径（兼容 PyInstaller 打包后的临时目录）
if getattr(sys, 'frozen', False):
    BASE_DIR = sys._MEIPASS
    CONFIG_DIR = os.path.dirname(sys.executable)  # 配置保存在 exe 同目录
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    CONFIG_DIR = BASE_DIR

SOUND_PATH = os.path.join(BASE_DIR, "ping_sound.wav")
ICON_PATH = os.path.join(BASE_DIR, "ping_icon.png")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except Exception:
        pass


def play_ping():
    """异步播放 ping 音效"""
    winsound.PlaySound(SOUND_PATH, winsound.SND_FILENAME | winsound.SND_ASYNC)


# ---------------------------------------------------------------------------
# Win32 低级钩子（替代 pynput，避免 PyInstaller 打包问题）
# ---------------------------------------------------------------------------

user32 = ctypes.windll.user32

# 64 位 Windows 上 LRESULT 是 64 位有符号整数
LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t

# 钩子类型
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

# 键盘消息
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

# 鼠标消息
WM_MOUSEMOVE = 0x0200

# 虚拟键码
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4  # Left Alt
VK_RMENU = 0xA5  # Right Alt


class KBDLLHOOKSTRUCT(ctypes.Structure):
    """低级键盘钩子数据结构"""
    _fields_ = [
        ("vkCode", ctypes.wintypes.DWORD),
        ("scanCode", ctypes.wintypes.DWORD),
        ("flags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    """低级鼠标钩子数据结构"""
    _fields_ = [
        ("pt", ctypes.wintypes.POINT),
        ("mouseData", ctypes.wintypes.DWORD),
        ("flags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


# 钩子回调函数类型：LRESULT CALLBACK(int nCode, WPARAM, LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(
    LRESULT, ctypes.c_int,
    ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM,
)

# 设置 Win32 API 函数签名（避免 64 位截断）
user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int, HOOKPROC, ctypes.wintypes.HINSTANCE, ctypes.wintypes.DWORD,
]
user32.SetWindowsHookExW.restype = ctypes.c_void_p

user32.CallNextHookEx.argtypes = [
    ctypes.c_void_p, ctypes.c_int,
    ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM,
]
user32.CallNextHookEx.restype = LRESULT

user32.GetMessageW.argtypes = [
    ctypes.POINTER(ctypes.wintypes.MSG),
    ctypes.wintypes.HWND, ctypes.c_uint, ctypes.c_uint,
]
user32.GetMessageW.restype = ctypes.c_int


# ---------------------------------------------------------------------------
# Ping 动画数据
# ---------------------------------------------------------------------------

class PingAnim:
    """单个 ping 动画的状态"""

    DURATION = 2.0  # 动画总时长（秒）

    def __init__(self, x: int, y: int):
        self.x = x
        self.y = y
        self.start = time.time()

    @property
    def progress(self) -> float:
        """动画进度 0.0 ~ 1.0"""
        return min((time.time() - self.start) / self.DURATION, 1.0)

    @property
    def finished(self) -> bool:
        return self.progress >= 1.0


# ---------------------------------------------------------------------------
# 信号桥（钩子线程 -> Qt 主线程）
# ---------------------------------------------------------------------------

class SignalBridge(QObject):
    ping_triggered = pyqtSignal(int, int)  # 鼠标坐标 (x, y)


# ---------------------------------------------------------------------------
# 手势检测（Win32 低级钩子实现）
# ---------------------------------------------------------------------------

class GestureDetector:
    THRESHOLD_PX = 80   # 向右滑动触发阈值（像素）
    COOLDOWN_S = 0.5    # 触发冷却时间（秒）

    def __init__(self, bridge: SignalBridge):
        self.bridge = bridge
        self.ctrl_pressed = False
        self.alt_pressed = False
        self.start_x: int | None = None  # 按下组合键时的鼠标起始 X
        self.last_trigger = 0.0
        self.last_mouse_x = 0
        self.last_mouse_y = 0

        # 保持回调引用，防止被 GC 回收
        self._kb_proc = HOOKPROC(self._keyboard_hook)
        self._mouse_proc = HOOKPROC(self._mouse_hook)

    def _both_held(self):
        """Ctrl 和 Alt 是否同时按住"""
        return self.ctrl_pressed and self.alt_pressed

    # -- 键盘钩子回调 --

    def _keyboard_hook(self, nCode, wParam, lParam):
        try:
            if nCode >= 0:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = kb.vkCode

                if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    if vk in (VK_LCONTROL, VK_RCONTROL):
                        self.ctrl_pressed = True
                    elif vk in (VK_LMENU, VK_RMENU):
                        self.alt_pressed = True
                    if self._both_held() and self.start_x is None:
                        self.start_x = self.last_mouse_x

                elif wParam in (WM_KEYUP, WM_SYSKEYUP):
                    if vk in (VK_LCONTROL, VK_RCONTROL):
                        self.ctrl_pressed = False
                    elif vk in (VK_LMENU, VK_RMENU):
                        self.alt_pressed = False
                    if not self._both_held():
                        self.start_x = None
        except Exception:
            pass
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    # -- 鼠标钩子回调 --

    def _mouse_hook(self, nCode, wParam, lParam):
        try:
            if nCode >= 0 and wParam == WM_MOUSEMOVE:
                ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                x, y = ms.pt.x, ms.pt.y
                self.last_mouse_x = x
                self.last_mouse_y = y

                if self._both_held():
                    if self.start_x is None:
                        self.start_x = x
                    elif x - self.start_x >= self.THRESHOLD_PX:
                        now = time.time()
                        if now - self.last_trigger >= self.COOLDOWN_S:
                            self.last_trigger = now
                            self.bridge.ping_triggered.emit(x, y)
                        # 重置起始点，防止一次滑动多次触发
                        self.start_x = x
        except Exception:
            pass
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def start(self):
        """安装钩子并启动消息循环（在后台线程中调用）"""
        user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, None, 0)
        user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, None, 0)

        # 低级钩子需要消息循环才能接收回调
        msg = ctypes.wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


# ---------------------------------------------------------------------------
# 透明覆盖层窗口
# ---------------------------------------------------------------------------

class OverlayWindow(QWidget):
    ICON_SIZE = 80  # ping 图标默认显示尺寸（像素）

    def __init__(self):
        super().__init__()
        self.pings: list[PingAnim] = []

        # 从配置加载图标大小
        cfg = load_config()
        self.ICON_SIZE = cfg.get("icon_size", 80)

        # 加载原始 ping 图标（保留原图用于不同尺寸缩放）
        self._original_pixmap = QPixmap(ICON_PATH)
        self.ping_pixmap = self._scale_icon(self.ICON_SIZE)

        # 全屏透明窗口：无边框、置顶、不显示在任务栏、鼠标穿透
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(QApplication.primaryScreen().virtualGeometry())

        # 刷新定时器 ~60fps
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    def _scale_icon(self, size: int) -> QPixmap:
        """从原始图标缩放到指定尺寸"""
        if self._original_pixmap.isNull():
            return self._original_pixmap
        return self._original_pixmap.scaled(
            size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation,
        )

    def set_icon_size(self, size: int):
        """调整 ping 图标显示尺寸并保存配置"""
        self.ICON_SIZE = size
        self.ping_pixmap = self._scale_icon(size)
        save_config({"icon_size": size})

    def add_ping(self, x: int, y: int):
        """在指定全局坐标处添加一个 ping 动画"""
        local = self.mapFromGlobal(QPoint(x, y))
        self.pings.append(PingAnim(local.x(), local.y()))
        play_ping()

    def _tick(self):
        """每帧清理已结束的动画，触发重绘"""
        self.pings = [p for p in self.pings if not p.finished]
        if self.pings:
            self.update()

    def paintEvent(self, _event):
        if not self.pings:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        for p in self.pings:
            self._draw_ping(painter, p)
        painter.end()

    def _draw_ping(self, painter: QPainter, p: PingAnim):
        t = p.progress

        # 最后 20% 淡出
        opacity = min(1.0, (1.0 - t) / 0.2) if t > 0.8 else 1.0

        # 扩散圆环（前 50% 时间内展开并淡出）
        if t < 0.5:
            rt = t / 0.5
            painter.setPen(QPen(QColor(255, 200, 0, int(180 * (1 - rt))), 2.5))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(p.x, p.y), 30 + rt * 90, 30 + rt * 90)

        # 弹出缩放：先放大到 1.2 倍再回弹到 1.0
        if t < 0.08:
            scale = (t / 0.08) * 1.2
        elif t < 0.16:
            scale = 1.2 - 0.2 * ((t - 0.08) / 0.08)
        else:
            scale = 1.0

        painter.save()
        painter.translate(p.x, p.y)
        painter.scale(scale, scale)
        painter.setOpacity(opacity)

        # 绘制 ping 图标（居中）
        if not self.ping_pixmap.isNull():
            hw = self.ping_pixmap.width() / 2
            hh = self.ping_pixmap.height() / 2
            painter.drawPixmap(int(-hw), int(-hh), self.ping_pixmap)

        painter.restore()


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # 信号桥：将钩子线程的事件安全传递到 Qt 主线程
    bridge = SignalBridge()
    overlay = OverlayWindow()
    bridge.ping_triggered.connect(overlay.add_ping)
    overlay.show()

    # 系统托盘图标 + 右键菜单
    tray = QSystemTrayIcon(QIcon(ICON_PATH), app)
    menu = QMenu()

    # 图标大小子菜单
    size_menu = menu.addMenu("图标大小")
    size_group = QActionGroup(size_menu)
    size_options = [("小", 40), ("中", 60), ("默认", 80), ("大", 120), ("超大", 160)]
    for label, size in size_options:
        action = size_group.addAction(size_menu.addAction(f"{label} ({size}px)"))
        action.setCheckable(True)
        if size == overlay.ICON_SIZE:
            action.setChecked(True)
        action.triggered.connect(lambda checked, s=size: overlay.set_icon_size(s))

    menu.addSeparator()
    menu.addAction("退出 / Quit").triggered.connect(app.quit)

    tray.setContextMenu(menu)
    tray._menu = menu  # 防止被 Python GC 回收
    tray.setToolTip("LOL 问号 Ping")
    tray.show()

    # 在后台线程启动手势检测（Win32 低级钩子 + 消息循环）
    detector = GestureDetector(bridge)
    threading.Thread(target=detector.start, daemon=True).start()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
