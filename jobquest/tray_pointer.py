"""Point at JobQuest's tray icon with an animated arrow drawn on the actual screen (Windows only).

A web page can't draw outside the browser, so the tray process does it: a borderless, click-through,
always-on-top layered window with a speech bubble and an arrow aimed at the icon's real position.

Windows 11 tucks new tray icons behind the ^ ("Show hidden icons") button, and then reports a made-up
position for the icon, so the arrow points at that button instead and says so. If the taskbar
auto-hides, the bubble says how to bring it up.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import math
import os
import sys
import threading
import time
from collections.abc import Iterator
from ctypes import wintypes
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFont

from .branding import GOLD, shield

log = logging.getLogger(__name__)
_showing = threading.Lock()


@dataclass
class Target:
    x: int  # where the arrow tip goes, in physical pixels
    y: int
    edge: str  # which screen edge the taskbar is on: bottom | top | left | right
    hidden: bool  # the icon is behind the ^ button
    autohide: bool  # the taskbar slides away until the mouse reaches the screen edge
    scale: float  # monitor DPI / 96
    monitor: tuple[int, int, int, int]


def point_at(hwnd: int, seconds: float = 9.0) -> dict:
    """Show the pointer without blocking, and say what it pointed at."""
    supported = sys.platform == "win32" and bool(hwnd)
    result = {"supported": supported, "shown": False, "hidden": False, "autohide": False, "edge": "bottom"}
    if not supported:
        return result
    try:
        with _per_monitor_dpi():
            target = _locate(hwnd)
    except Exception:  # a nice-to-have: never fail the caller over it
        log.exception("Couldn't locate the tray icon")
        return result
    if _showing.acquire(blocking=False):  # one pointer at a time
        seconds += 5 if target.autohide else 0  # time to go and fetch the taskbar
        threading.Thread(target=_run, args=(target, seconds), name="tray-pointer", daemon=True).start()
    return {**result, "shown": True, "hidden": target.hidden, "autohide": target.autohide, "edge": target.edge}


# ---------- Win32 plumbing (own WinDLL handles, so pystray's ctypes prototypes stay untouched) ----------

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shcore = ctypes.WinDLL("shcore", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    class NOTIFYICONIDENTIFIER(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("guidItem", GUID)]

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
                    ("uEdge", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]  # fmt: skip

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]  # fmt: skip

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]  # fmt: skip

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    # Declare every call: without argtypes ctypes passes ints as 32-bit, and 64-bit handles overflow.
    shell32.Shell_NotifyIconGetRect.argtypes = [ctypes.POINTER(NOTIFYICONIDENTIFIER), ctypes.POINTER(wintypes.RECT)]
    shell32.Shell_NotifyIconGetRect.restype = ctypes.c_long  # HRESULT
    shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]
    shell32.SHAppBarMessage.restype = ctypes.c_size_t
    shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, ctypes.c_int, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT)]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                       wintypes.HINSTANCE, wintypes.LPVOID]  # fmt: skip
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                           ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                           wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]  # fmt: skip
    user32.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    user32.MonitorFromRect.restype = wintypes.HMONITOR
    user32.GetDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wintypes.HANDLE, wintypes.DWORD]  # fmt: skip
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    _wndproc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))  # keep a reference: ctypes callbacks get GC'd
    _class_atom = 0


@contextlib.contextmanager
def _per_monitor_dpi() -> Iterator[None]:
    """Work in real pixels, so the arrow is crisp and lands exactly on the icon at any scaling."""
    previous = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    try:
        yield
    finally:
        if previous:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(previous))


def _locate(hwnd: int) -> Target:
    abd = APPBARDATA(cbSize=ctypes.sizeof(APPBARDATA))
    autohide = bool(shell32.SHAppBarMessage(4, ctypes.byref(abd)) & 1)  # ABM_GETSTATE: ABS_AUTOHIDE
    shell32.SHAppBarMessage(5, ctypes.byref(abd))  # ABM_GETTASKBARPOS: where the taskbar sits when showing
    bar = abd.rc
    edge = {0: "left", 1: "top", 2: "right", 3: "bottom"}.get(abd.uEdge, "bottom")
    horizontal = edge in ("bottom", "top")

    monitor = user32.MonitorFromRect(ctypes.byref(bar), 1)  # MONITOR_DEFAULTTOPRIMARY
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
    shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))  # MDT_EFFECTIVE_DPI
    scale = (dpi_x.value or 96) / 96
    m = info.rcMonitor

    def along(rect: tuple[int, int, int, int]) -> int:
        """Position along the taskbar. (Across it, an auto-hidden taskbar may be slid off screen.)"""
        return (rect[0] + rect[2]) // 2 if horizontal else (rect[1] + rect[3]) // 2

    # The notification area. Its first slot is the ^ button: a real window on Windows 10 (hidden when
    # nothing is tucked away), drawn by the taskbar itself on Windows 11.
    notify = user32.FindWindowExW(user32.FindWindowW("Shell_TrayWnd", None), None, "TrayNotifyWnd", None)
    area = _window_rect(notify) if notify else None
    chevron = None
    if area:
        button = user32.FindWindowExW(notify, None, "Button", None)
        if button:
            chevron = _window_rect(button) if user32.IsWindowVisible(button) else None
        else:
            slot = round(32 * scale)
            chevron = (area[0], area[1], area[0] + slot, area[3]) if horizontal else (area[0], area[1], area[2], area[1] + slot)

    nid = NOTIFYICONIDENTIFIER(cbSize=ctypes.sizeof(NOTIFYICONIDENTIFIER), hWnd=hwnd, uID=0)  # pystray's uID is 0
    r = wintypes.RECT()
    found = shell32.Shell_NotifyIconGetRect(ctypes.byref(nid), ctypes.byref(r)) == 0
    icon = (r.left, r.top, r.right, r.bottom)
    if area:  # on the taskbar = in the notification area, past the ^ button
        first = (chevron[2] if horizontal else chevron[3]) if chevron else (area[0] if horizontal else area[1])
        last = area[2] if horizontal else area[3]
    else:
        first, last = (bar.left, bar.right) if horizontal else (bar.top, bar.bottom)
    on_bar = found and first <= along(icon) <= last
    visible = on_bar and _promoted() is not False  # Windows 11 also records whether it's shown; trust a "no"

    if visible:
        spot = along(icon)
    elif chevron:
        spot = along(chevron)
    else:  # unknown layout: aim near the clock
        spot = bar.right - round(190 * scale) if horizontal else bar.bottom - round(110 * scale)
    middle = (bar.top + bar.bottom) // 2 if horizontal else (bar.left + bar.right) // 2
    x, y = (spot, middle) if horizontal else (middle, spot)
    gap = round(14 * scale)  # stop just short of the icon so it stays visible
    tip = {"bottom": (x, y - gap), "top": (x, y + gap), "left": (x + gap, y), "right": (x - gap, y)}[edge]
    return Target(tip[0], tip[1], edge, not visible, autohide, scale, (m.left, m.top, m.right, m.bottom))


def _window_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _promoted() -> bool | None:
    """Windows 11 records per app whether its tray icon sits on the taskbar or stays behind ^.
    None when there's no record (Windows 10, or not written yet)."""
    import winreg

    buffer = ctypes.create_unicode_buffer(1024)
    kernel32.GetModuleFileNameW(None, buffer, len(buffer))
    ours = os.path.normcase(buffer.value)
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\NotifyIconSettings")
    except OSError:
        return None
    with root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            try:
                with winreg.OpenKey(root, winreg.EnumKey(root, i)) as key:
                    if os.path.normcase(winreg.QueryValueEx(key, "ExecutablePath")[0]) != ours:
                        continue
                    try:
                        return bool(winreg.QueryValueEx(key, "IsPromoted")[0])
                    except FileNotFoundError:
                        return False  # never switched on
            except OSError:
                continue
    return None


# ---------- drawing ----------


def _font(names: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _bubble(target: Target) -> Image.Image:
    s = target.scale
    if target.autohide:
        then = "click  ^  and then the gold shield." if target.hidden else "click the gold shield."
        title, lines = "JobQuest is in your taskbar!", [f"Move your mouse to the {target.edge} edge", "so the taskbar pops up, then", then]
    elif target.hidden:
        title, lines = "JobQuest is in here!", ["Click  ^  (show hidden icons),", "then the gold shield."]
    else:
        title, lines = "JobQuest lives here!", ["Click the gold shield any time", "to open JobQuest."]
    title_font = _font(("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf"), round(17 * s))
    body_font = _font(("segoeui.ttf", "arial.ttf"), round(14 * s))
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    text_w = max(probe.textbbox((0, 0), t, font=f)[2] for t, f in [(title, title_font), *((ln, body_font) for ln in lines)])
    icon = round(40 * s)
    pad = round(14 * s)
    w = pad + icon + round(12 * s) + text_w + pad
    h = pad + round(22 * s) + len(lines) * round(19 * s) + pad
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    border = max(2, round(2 * s))
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=round(14 * s), fill=(27, 19, 54, 245), outline=(*GOLD, 255), width=border)
    emblem = shield(icon * 4).resize((icon, icon), Image.LANCZOS)
    img.paste(emblem, (pad, (h - icon) // 2), emblem)
    x = pad + icon + round(12 * s)
    d.text((x, pad - round(2 * s)), title, font=title_font, fill=(*GOLD, 255))
    for i, line in enumerate(lines):
        d.text((x, pad + round(22 * s) + i * round(19 * s)), line, font=body_font, fill=(236, 232, 255, 255))
    return img


def _arrow(length: int, s: float) -> Image.Image:
    """A gold arrow pointing down, tip at the bottom centre, with a dark outline so it reads on any wallpaper."""
    shaft, head = max(6, round(7 * s)), round(30 * s)
    w = head + round(8 * s)
    img = Image.new("RGBA", (w, length), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = w / 2
    for colour, grow in (((14, 10, 26, 230), round(3 * s)), ((*GOLD, 255), 0)):
        d.rectangle([cx - shaft / 2 - grow, 0, cx + shaft / 2 + grow, length - head], fill=colour)
        d.polygon([(cx - head / 2 - grow, length - head - grow), (cx + head / 2 + grow, length - head - grow),
                   (cx, length - 1)], fill=colour)  # fmt: skip
    return img


def _compose(target: Target) -> tuple[Image.Image, int, int]:
    """The whole pointer image, plus where its top-left corner goes on screen."""
    s = target.scale
    bubble = _bubble(target)
    arrow = _arrow(round(84 * s), s)
    rotate = {"bottom": 0, "top": 180, "left": 270, "right": 90}[target.edge]  # arrow points at the taskbar
    arrow = arrow.rotate(rotate, expand=True)
    gap = round(6 * s)
    ml, mt, mr, mb = target.monitor
    margin = round(12 * s)
    bw, bh = bubble.size
    aw, ah = arrow.size
    if target.edge in ("bottom", "top"):
        w, h = max(bw, aw), bh + gap + ah
        left = min(max(target.x - w // 2, ml + margin), mr - margin - w)
        top = target.y - h if target.edge == "bottom" else target.y
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ax = target.x - left - aw // 2
        if target.edge == "bottom":
            img.paste(bubble, ((w - bw) // 2, 0), bubble)
            img.paste(arrow, (ax, bh + gap), arrow)
        else:
            img.paste(arrow, (ax, 0), arrow)
            img.paste(bubble, ((w - bw) // 2, ah + gap), bubble)
    else:
        w, h = bw + gap + aw, max(bh, ah)
        top = min(max(target.y - h // 2, mt + margin), mb - margin - h)
        left = target.x if target.edge == "left" else target.x - w
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ay = target.y - top - ah // 2
        if target.edge == "left":
            img.paste(arrow, (0, ay), arrow)
            img.paste(bubble, (aw + gap, (h - bh) // 2), bubble)
        else:
            img.paste(bubble, (0, (h - bh) // 2), bubble)
            img.paste(arrow, (bw + gap, ay), arrow)
    return img, left, top


# ---------- the window ----------


def _run(target: Target, seconds: float) -> None:
    try:
        with _per_monitor_dpi():
            _animate(target, seconds)
    except Exception:
        log.exception("Tray pointer failed")
    finally:
        _showing.release()


def _animate(target: Target, seconds: float) -> None:
    global _class_atom
    image, left, top = _compose(target)
    w, h = image.size
    hinst = kernel32.GetModuleHandleW(None)
    if not _class_atom:
        wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=_wndproc, hInstance=hinst,
                         lpszClassName="JobQuestTrayPointer")  # fmt: skip
        _class_atom = user32.RegisterClassExW(ctypes.byref(wc))
    # layered + topmost + no taskbar button + click-through + never steals focus
    ex_style = 0x80000 | 0x8 | 0x80 | 0x20 | 0x8000000
    hwnd = user32.CreateWindowExW(ex_style, "JobQuestTrayPointer", "JobQuest", 0x80000000, left, top, w, h,
                                  None, None, hinst, None)  # fmt: skip
    if not hwnd:
        raise OSError(ctypes.get_last_error(), "CreateWindowExW failed")

    # Premultiplied BGRA pixels into a DIB section, then hand it to the window.
    r, g, b, a = image.split()
    pixels = Image.merge("RGBA", (ImageChops.multiply(b, a), ImageChops.multiply(g, a), ImageChops.multiply(r, a), a))
    raw = pixels.tobytes()
    header = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32)
    screen = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(screen)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(memdc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, raw, len(raw))
    old = gdi32.SelectObject(memdc, bitmap)
    size, origin = wintypes.SIZE(w, h), wintypes.POINT(0, 0)
    blend = BLENDFUNCTION(0, 0, 0, 1)  # AC_SRC_OVER, per-pixel alpha
    msg = wintypes.MSG()
    dx, dy = {"bottom": (0, -1), "top": (0, 1), "left": (1, 0), "right": (-1, 0)}[target.edge]
    amplitude = 12 * target.scale

    def frame(alpha: int, t: float) -> None:
        bob = abs(math.sin(t * 3.2)) * amplitude  # bounces away from the icon and back
        pos = wintypes.POINT(round(left + dx * bob), round(top + dy * bob))
        blend.SourceConstantAlpha = max(0, min(255, alpha))
        user32.UpdateLayeredWindow(hwnd, screen, ctypes.byref(pos), ctypes.byref(size), memdc, ctypes.byref(origin),
                                   0, ctypes.byref(blend), 2)  # ULW_ALPHA  # fmt: skip
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):  # PM_REMOVE: keep the window responsive
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    try:
        frame(0, 0)
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        start = time.monotonic()
        fade_in, fade_out = 0.25, 0.5
        while (t := time.monotonic() - start) < seconds + fade_out:
            if t < fade_in:
                alpha = 255 * t / fade_in
            elif t > seconds:
                alpha = 255 * (1 - (t - seconds) / fade_out)
            else:
                alpha = 255
            frame(round(alpha), t)
            time.sleep(1 / 60)
    finally:
        user32.DestroyWindow(hwnd)
        gdi32.SelectObject(memdc, old)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memdc)
        user32.ReleaseDC(None, screen)
