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
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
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

    class Portal(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<!doctype html><title>Test Lumora</title>")
            if self.path == "/lumora":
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

            def child_size():
                handle = child()
                rect = wintypes.RECT()
                return (rect.right, rect.bottom) if handle and user.GetClientRect(handle, ctypes.byref(rect)) else None

            try:
                send(action="layout", bounds=[160, 22, 520, 410])
                send(action="open", url=f"http://127.0.0.1:{portal.server_port}/lumora#token=fixture", title="Lumora")
                wait_for(lambda: child_size() == (520, 410) and user.IsWindowVisible(child()), "mostrar como ventana hija")
                wait_for(loaded.is_set, "cargar la web en WebView2")
                send(action="layout", bounds=[132, 44, 584, 465])
                wait_for(lambda: child_size() == (584, 465), "redimensionar el panel")
                send(action="layout", bounds=None)
                wait_for(lambda: not user.IsWindowVisible(child()), "ocultar el panel")
                send(action="layout", bounds=[132, 44, 584, 465])
                wait_for(lambda: user.IsWindowVisible(child()), "restaurar el panel")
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
    print("OK: WebView2 cargó Lumora dentro de la ventana padre, se redimensionó, se ocultó y se cerró.")
