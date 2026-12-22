"""Position a native WebView2 surface inside Blender on Windows."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


def supports_platform():
    return sys.platform == "win32" and platform.machine().upper() in {"AMD64", "X86_64"}


def executable():
    if not supports_platform():
        return None
    path = Path(__file__).parent / "webview" / "Lumora.Blender.WebView.exe"
    return path if path.is_file() else None


def pane_bounds(window_size, client_size, area, width_percent):
    """Convert the 3D region from Blender's bottom-left origin to Win32 client pixels."""
    width, height = window_size
    client_width, client_height = client_size
    if min(width, height, client_width, client_height) <= 0:
        return None
    x, y, area_width, area_height = area
    left = max(0, round(x * client_width / width))
    right = min(client_width, round((x + area_width) * client_width / width))
    top = max(0, round((height - y - area_height) * client_height / height))
    bottom = min(client_height, round((height - y) * client_height / height))
    viewport_width = right - left
    if viewport_width < 520 or bottom - top < 220:
        return None
    pane_width = min(viewport_width - 140, max(380, round(viewport_width * width_percent / 100)))
    return [right - pane_width, top, pane_width, bottom - top]


class Win32:
    def __init__(self):
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetForegroundWindow.argtypes = []
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user.GetClientRect.restype = wintypes.BOOL
        self.user.IsIconic.argtypes = [wintypes.HWND]
        self.user.IsIconic.restype = wintypes.BOOL

    def foreground_blender_window(self):
        handle = self.user.GetForegroundWindow()
        process = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(handle, ctypes.byref(process))
        return handle if process.value == os.getpid() else None

    def client_size(self, handle):
        rect = wintypes.RECT()
        if self.user.IsIconic(handle) or not self.user.GetClientRect(handle, ctypes.byref(rect)):
            return (0, 0)
        return (rect.right, rect.bottom)


class WebPane:
    def __init__(self, binary, context):
        self.win32 = Win32()
        self.handle = self.win32.foreground_blender_window()
        if not self.handle:
            raise RuntimeError("Activa la ventana de Blender y vuelve a abrir el panel.")
        self.window = context.window.as_pointer()
        self.workspace = context.workspace.as_pointer()
        self.area = context.area.as_pointer()
        self.bounds = None
        self.url = None
        self.process = subprocess.Popen(
            [str(binary), str(self.handle), str(os.getpid())],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def owns(self, context):
        return (self.window, self.workspace, self.area) == (
            context.window.as_pointer(), context.workspace.as_pointer(), context.area.as_pointer()
        )

    def send(self, **message):
        # The link token travels through the private pipe and URL fragment.
        self.process.stdin.write((json.dumps(message, ensure_ascii=True) + "\n").encode("ascii"))
        self.process.stdin.flush()

    def open(self, url, title):
        if self.url != url:
            self.send(action="open", url=url, title=title)
            self.url = url

    def update(self, windows, width_percent):
        if self.process.poll() is not None:
            return False
        window = next((item for item in windows if item.as_pointer() == self.window), None)
        if window is None:
            return False
        bounds = None
        if window.workspace.as_pointer() == self.workspace:
            area = next((item for item in window.screen.areas if item.as_pointer() == self.area), None)
            if area and area.type == "VIEW_3D":
                region = next((item for item in area.regions if item.type == "WINDOW"), None)
                if region:
                    # The N sidebar can overlap the main region in Blender.
                    sidebar = next((item for item in area.regions if item.type == "UI"), None)
                    right = region.x + region.width
                    if sidebar and sidebar.width > 1 and region.x < sidebar.x < right:
                        right = sidebar.x
                    bounds = pane_bounds((window.width, window.height), self.win32.client_size(self.handle),
                                         (region.x, region.y, right - region.x, region.height), width_percent)
        if self.bounds != bounds:
            self.send(action="layout", bounds=bounds)
            self.bounds = bounds
        return True

    def close(self):
        try:
            self.process.stdin.close()
        except OSError:
            pass
