"""Measure the normal and maximized placement of native Studio windows."""
import ctypes as ct
from ctypes import wintypes as wt
import time

user = ct.WinDLL('user32', use_last_error=True)
callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class Placement(ct.Structure):
    _fields_ = [('length', wt.UINT), ('flags', wt.UINT), ('show', wt.UINT),
                ('minimum', wt.POINT), ('maximum', wt.POINT), ('normal', wt.RECT)]

user.EnumWindows.argtypes = [callback, wt.LPARAM]
user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
user.IsWindowVisible.argtypes = [wt.HWND]
user.GetWindowPlacement.argtypes = [wt.HWND, ct.POINTER(Placement)]
user.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT]
user.ShowWindowAsync.argtypes = [wt.HWND, ct.c_int]


def prepare():
    user.SetProcessDPIAware()


def wait_for(read, accept):
    deadline = time.monotonic() + 40
    while True:
        value = read()
        if accept(value):
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f'Native window state timed out: {value!r}')
        time.sleep(.15)


def frames(pid):
    windows = {}

    @callback
    def visit(handle, _):
        owner = wt.DWORD()
        user.GetWindowThreadProcessId(handle, ct.byref(owner))
        if owner.value == pid and user.IsWindowVisible(handle):
            placement = Placement(length=ct.sizeof(Placement))
            if user.GetWindowPlacement(handle, ct.byref(placement)):
                r = placement.normal
                if r.right-r.left >= 320 and r.bottom-r.top >= 240:
                    windows[handle] = ([r.left, r.top, r.right-r.left, r.bottom-r.top], placement.show)
        return True

    if not user.EnumWindows(visit, 0):
        raise ct.WinError(ct.get_last_error())
    return windows


def place_satellite(pid, main):
    visible = wait_for(lambda: frames(pid), lambda ws: main in ws and len(ws) == 2)
    satellite, = (h for h in visible if h != main)
    work = wt.RECT()
    if not user.SystemParametersInfoW(0x0030, 0, ct.byref(work), 0):
        raise ct.WinError(ct.get_last_error())
    width = min(700, work.right-work.left-60)
    height = min(460, work.bottom-work.top-60)
    if not user.SetWindowPos(satellite, None, work.left+28, work.top+34, width, height, 0x4014):
        raise ct.WinError(ct.get_last_error())
    rect, _ = wait_for(lambda: frames(pid)[satellite], lambda f: f[0][2:] == [width, height])
    user.ShowWindowAsync(satellite, 3)
    wait_for(lambda: frames(pid)[satellite], lambda f: f == (rect, 3))
    return rect


def verify_reopened(pid, rect):
    visible = wait_for(lambda: frames(pid), lambda ws: len(ws) == 2 and (rect, 3) in ws.values())
    satellite, = (h for h in visible if visible[h] == (rect, 3))
    main, = (h for h in visible if h != satellite)
    user.ShowWindowAsync(satellite, 9)
    wait_for(lambda: frames(pid)[satellite], lambda f: f[0] == rect and f[1] != 3)
    return main
