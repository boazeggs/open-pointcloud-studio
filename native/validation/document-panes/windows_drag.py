"""Send native left-button drags to the window on the Windows test desktop."""
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL('user32', use_last_error=True)
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetForegroundWindow.restype = wintypes.HWND


def prepare():
    # Use physical pixels for both client geometry and pointer motion.
    user32.SetProcessDPIAware()


def fit(hwnd):
    desktop = wintypes.RECT()
    assert user32.SystemParametersInfoW(0x30, 0, ctypes.byref(desktop), 0)
    width = min(1200, desktop.right - desktop.left - 12)
    height = min(850, desktop.bottom - desktop.top - 12)
    assert user32.MoveWindow(wintypes.HWND(hwnd), desktop.left + 6, desktop.top + 6, width, height, True)
    time.sleep(.6)


def drag(hwnd, label):
    user32.SetForegroundWindow(hwnd)
    time.sleep(.3)
    assert user32.GetForegroundWindow() == hwnd, 'Expected the Studio window in front'
    rect = wintypes.RECT()
    origin = wintypes.POINT()
    assert user32.GetClientRect(hwnd, ctypes.byref(rect))
    assert user32.ClientToScreen(hwnd, ctypes.byref(origin))
    dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd)) / 96
    width, height = rect.right / dpi, rect.bottom / dpi
    panes_mid_y = (152 + height - 22) / 2
    gestures = {
        'plan': ((135, 168), (width / 2, height - 45)),
        'elevation': ((395, panes_mid_y + 10), (width - 253, panes_mid_y + 80)),
        'photo': ((395, 168), (width - 253, (168 + panes_mid_y) / 2)),
    }
    start, end = gestures[label]
    def move(x, y):
        sx, sy = origin.x + round(x * dpi), origin.y + round(y * dpi)
        assert user32.SetCursorPos(sx, sy)
        actual = wintypes.POINT()
        assert user32.GetCursorPos(ctypes.byref(actual))
        assert (actual.x, actual.y) == (sx, sy), (label, actual.x, actual.y, sx, sy)
        time.sleep(.12)
    move(*start)
    user32.mouse_event(2, 0, 0, 0, 0)
    try:
        move(start[0] + 12, start[1])
        for step in range(1, 7):
            move(*(a + (b-a)*step/6 for a,b in zip(start, end)))
    finally:
        user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(.3)
    move(5, 5)
    return dict(label=label, start=start, end=end, client=[width,height], dpi=dpi)
