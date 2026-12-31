"""Which monitor is which, and where the four windows go."""

from __future__ import annotations

import sys
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Screen:
    x: int
    y: int
    w: int
    h: int
    name: str = ""

    def out(self) -> dict:
        return asdict(self)


def find_tv(screens: list[Screen]) -> int:
    """The TV hangs above the other two, so it is the highest one. Side by side, it is the
    biggest. Steady can pick another on Jarvis."""
    if len(screens) < 2:
        return 0
    top = min(range(len(screens)), key=lambda i: screens[i].y)
    rest = [s for i, s in enumerate(screens) if i != top]
    if all(screens[top].y + screens[top].h <= s.y + s.h // 4 for s in rest):
        return top
    return max(range(len(screens)), key=lambda i: (screens[i].w * screens[i].h, -i))


def plan(screens: list[Screen], tv: int | None = None, windows: int = 4) -> list[Screen]:
    """Where each window goes: two side by side on each monitor that isn't the TV, left to
    right. With one screen they share it in a two by two."""
    if not screens:
        return []
    tv = find_tv(screens) if tv is None or not 0 <= tv < len(screens) else tv
    desks = sorted((s for i, s in enumerate(screens) if i != tv or len(screens) == 1),
                   key=lambda s: (s.x, s.y))[:2]
    per = -(-windows // len(desks))
    out = []
    for d in desks:
        cols, rows = (2, max(1, per // 2)) if d.w >= d.h or per > 2 else (1, per)
        for n in range(per):
            c, r = n % cols, n // cols
            w, h = d.w // cols, d.h // rows
            out.append(Screen(d.x + c * w, d.y + r * h, w, h, d.name))
    return out[:windows]


def _user32():
    import ctypes

    user32 = ctypes.windll.user32
    try:  # real pixels on every monitor, not scaled ones
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()
    return user32


def place(title: str, at: Screen) -> bool:
    """Put the window with this title exactly there. Chrome's own position flags count in
    scaled pixels, which go wrong when the TV and the monitors are scaled differently."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32, hit = _user32(), []

    def one(hwnd, _):
        buf = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(hwnd, buf, 200)
        if user32.IsWindowVisible(hwnd) and buf.value.startswith(title):
            hit.append(hwnd)
        return 1

    proto = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(proto(one), 0)
    for hwnd in hit[:1]:
        user32.ShowWindow(hwnd, 9)  # not maximized
        for _ in range(2):  # moving to a monitor with another scale resizes it once
            user32.SetWindowPos(wintypes.HWND(hwnd), None, at.x, at.y, at.w, at.h, 0x0014)
    return bool(hit)


def read() -> list[Screen]:
    """The monitors, as Windows lays them out (work area, so the taskbar stays clear)."""
    if sys.platform != "win32":
        return [Screen(0, 0, 1920, 1080, "test")]
    import ctypes
    from ctypes import wintypes

    user32 = _user32()

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                    ("szDevice", wintypes.WCHAR * 32)]

    found: list[Screen] = []

    def one(handle, _dc, _rect, _data):
        i = Info()
        i.cbSize = ctypes.sizeof(Info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(i)):
            r = i.rcWork
            found.append(Screen(r.left, r.top, r.right - r.left, r.bottom - r.top, i.szDevice))
        return 1

    proto = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                               ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    user32.EnumDisplayMonitors(None, None, proto(one), 0)
    return found
