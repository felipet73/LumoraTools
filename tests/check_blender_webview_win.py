"""Smoke test the packaged Windows browser with an ordinary native parent window."""
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, sleep


def verify(binary: Path):
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
        wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user.CreateWindowExW.restype = wintypes.HWND
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetWindow.restype = wintypes.HWND
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    enum_callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumChildWindows.argtypes = [wintypes.HWND, enum_callback, wintypes.LPARAM]
    user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                         wintypes.UINT, wintypes.UINT, ctypes.POINTER(wintypes.WPARAM)]
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.DestroyWindow.argtypes = [wintypes.HWND]
    user.PeekMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT,
    ]
    user.TranslateMessage.argtypes = user.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
    user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    parent = user.CreateWindowExW(0, "STATIC", "Lumora test host", 0x16CF0000,
                                  20, 20, 900, 700, None, None, None, None)
    if not parent:
        raise ctypes.WinError(ctypes.get_last_error())

    loaded = Event()
    opened = []

    class Portal(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<!doctype html><title>Test Lumora</title>")
            if self.path == "/lumora":
                opened.append(self.path)
                loaded.set()

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Portal) as portal:
        Thread(target=portal.serve_forever, daemon=True).start()
        with subprocess.Popen([str(binary.resolve()), str(parent), str(os.getpid())], stdin=subprocess.PIPE,
                              text=True, encoding="ascii", creationflags=subprocess.CREATE_NO_WINDOW) as process:

            def send(**message):
                process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()

            def wait_for(predicate, operation, allow_exit=False):
                deadline = monotonic() + 25
                message = wintypes.MSG()
                while monotonic() < deadline:
                    if predicate():
                        return
                    if not allow_exit and process.poll() is not None:
                        raise RuntimeError(f"WebView cerró con código {process.returncode} durante {operation}")
                    while user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                        user.TranslateMessage(ctypes.byref(message))
                        user.DispatchMessageW(ctypes.byref(message))
                    sleep(.03)
                raise TimeoutError(operation)

            def child():
                return user.GetWindow(parent, 5)  # GW_CHILD

            def child_rect():
                handle = child()
                rect = wintypes.RECT()
                if handle and user.GetWindowRect(handle, ctypes.byref(rect)):
                    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
                return (0, 0, 0, 0)

            def find_control(text):
                matches = []

                @enum_callback
                def match(control, _):
                    if not user.IsWindowVisible(control):
                        return True
                    buffer = ctypes.create_unicode_buffer(128)
                    result = wintypes.WPARAM()
                    user.SendMessageTimeoutW(control, 0x000D, len(buffer), ctypes.addressof(buffer),
                                             2, 100, ctypes.byref(result))  # WM_GETTEXT
                    if buffer.value == text:
                        matches.append(control)
                        return False
                    return True

                user.EnumChildWindows(child(), match, 0)
                return matches[0] if matches else None

            def click(text):
                wait_for(lambda: find_control(text), "encontrar " + text)
                assert user.PostMessageW(find_control(text), 0x00F5, 0, 0)  # BM_CLICK

            try:
                send(action="layout", bounds=[16, 22, 820, 575], widthPercent=42)
                send(action="open", url=f"http://127.0.0.1:{portal.server_port}/lumora#token=fixture", title="Lumora")
                wait_for(lambda: child_rect()[2] > 0 and user.IsWindowVisible(child()), "mostrar como ventana hija")
                wait_for(loaded.is_set, "cargar la web en WebView2")
                initial = child_rect()
                assert initial[2] < 520 and initial[3] < 480, initial

                wait_for(lambda: find_control("⠿  Lumora"), "encontrar la barra de arrastre")
                header = find_control("⠿  Lumora")
                assert user.PostMessageW(header, 0x0201, 1, (8 << 16) | 12)  # WM_LBUTTONDOWN
                assert user.PostMessageW(header, 0x0200, 1, (75 << 16) | ((12 - 138) & 0xFFFF))  # WM_MOUSEMOVE
                assert user.PostMessageW(header, 0x0202, 0, (8 << 16) | 12)  # WM_LBUTTONUP
                try:
                    wait_for(lambda: child_rect()[0] < initial[0] - 80 and child_rect()[1] > initial[1] + 30, "arrastrar el panel")
                except TimeoutError as error:
                    raise TimeoutError(f"{error}: {initial} → {child_rect()}") from error
                moved = child_rect()

                click("Ocultar")
                wait_for(lambda: child_rect()[3] < 80, "reducir a una pestaña")
                click("Mostrar Lumora")
                wait_for(lambda: child_rect() == moved, "restaurar el panel en la posición elegida")
                send(action="toggle")
                wait_for(lambda: child_rect()[3] < 80, "ocultar desde Blender")
                send(action="show")
                wait_for(lambda: child_rect() == moved, "mostrar desde Blender")
                assert len(opened) == 1, "Mostrar el panel volvió a cargar la página"

                send(action="layout", bounds=[26, 32, 700, 415], widthPercent=42)
                wait_for(lambda: 200 < child_rect()[3] < moved[3], "ajustar el panel al reducir la vista")
                send(action="layout", bounds=None)
                wait_for(lambda: not user.IsWindowVisible(child()), "ocultar al cambiar de espacio de trabajo")
                send(action="layout", bounds=[16, 22, 820, 575], widthPercent=42)
                wait_for(lambda: user.IsWindowVisible(child()) and child_rect() == moved, "restaurar el espacio de trabajo")
                process.stdin.close()
                wait_for(lambda: process.poll() is not None, "cerrar al desconectar Python", allow_exit=True)
                assert process.returncode == 0
            finally:
                if process.poll() is None:
                    process.terminate()
                portal.shutdown()
                user.DestroyWindow(parent)


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
    print("OK: WebView2 cargó Lumora, se movió, se ocultó y se restauró sin perder su posición ni recargar.")
