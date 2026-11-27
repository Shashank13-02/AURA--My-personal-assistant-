"""Win32 window discovery and verified arrangement through a narrow tool interface."""

import ctypes
import os
from ctypes import wintypes

from aura.models import Tool


class WindowAgent:
    @staticmethod
    def api():
        if os.name != "nt":
            raise RuntimeError("Window controls are supported on Windows only.")
        api = ctypes.WinDLL("user32", use_last_error=True)
        api.IsWindowVisible.argtypes = [wintypes.HWND]
        api.IsWindowVisible.restype = wintypes.BOOL
        api.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        api.GetWindowTextLengthW.restype = ctypes.c_int
        api.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        api.GetWindowTextW.restype = ctypes.c_int
        api.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        api.GetWindowRect.restype = wintypes.BOOL
        api.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        api.ShowWindow.restype = wintypes.BOOL
        api.MoveWindow.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.BOOL,
        ]
        api.MoveWindow.restype = wintypes.BOOL
        api.SystemParametersInfoW.argtypes = [
            wintypes.UINT,
            wintypes.UINT,
            wintypes.LPVOID,
            wintypes.UINT,
        ]
        api.SystemParametersInfoW.restype = wintypes.BOOL
        return api

    def list_windows(self):
        api, windows = self.api(), []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def callback(handle, _):
            if api.IsWindowVisible(handle):
                length = api.GetWindowTextLengthW(handle)
                if length:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    api.GetWindowTextW(handle, buffer, length + 1)
                    rectangle = wintypes.RECT()
                    if api.GetWindowRect(handle, ctypes.byref(rectangle)):
                        windows.append(
                            {
                                "id": int(handle),
                                "title": buffer.value,
                                "rect": [
                                    rectangle.left,
                                    rectangle.top,
                                    rectangle.right,
                                    rectangle.bottom,
                                ],
                            }
                        )
            return True

        function = callback_type(callback)
        api.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        api.EnumWindows.restype = wintypes.BOOL
        if not api.EnumWindows(function, 0):
            error = ctypes.get_last_error()
            if not error:
                raise RuntimeError("Window enumeration is unavailable from this desktop session.")
            raise ctypes.WinError(error)
        return {
            "message": "\n".join(item["title"] for item in windows) or "No visible titled windows.",
            "windows": windows,
        }

    def match(self, title):
        if not title.strip():
            raise ValueError("A window title is required.")
        windows = self.list_windows()["windows"]
        exact = [window for window in windows if window["title"].casefold() == title.casefold()]
        matches = exact or [
            window for window in windows if title.casefold() in window["title"].casefold()
        ]
        if not matches:
            raise ValueError(f"No visible window matches {title!r}.")
        if len(matches) != 1:
            raise ValueError("More than one window matches. Use its full title from windows.list.")
        return matches[0]

    def arrange(self, title, side):
        if side not in ("left", "right"):
            raise ValueError("side must be left or right.")
        window, api = self.match(title), self.api()
        area = wintypes.RECT()
        if not api.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
            raise ctypes.WinError(ctypes.get_last_error())
        middle = area.left + (area.right - area.left) // 2
        left, right = (area.left, middle) if side == "left" else (middle, area.right)
        api.ShowWindow(window["id"], 9)  # SW_RESTORE
        if not api.MoveWindow(
            window["id"], left, area.top, right - left, area.bottom - area.top, True
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        rectangle = wintypes.RECT()
        if not api.GetWindowRect(window["id"], ctypes.byref(rectangle)):
            raise ctypes.WinError(ctypes.get_last_error())
        actual = [rectangle.left, rectangle.top, rectangle.right, rectangle.bottom]
        expected = [left, area.top, right, area.bottom]
        if any(abs(first - second) > 20 for first, second in zip(actual, expected)):
            raise RuntimeError(
                "The application did not accept the requested arrangement. "
                f"Actual rectangle: {actual}"
            )
        return {
            "message": f"Arranged {window['title']} on the {side} of the primary desktop.",
            "window": window["title"],
            "rect": actual,
        }

    def tools(self):
        return [
            Tool(
                "windows.list", "List visible Windows titles and rectangles.", {}, self.list_windows
            ),
            Tool(
                "windows.arrange",
                "Arrange one uniquely matched window on the left/right of the primary desktop.",
                {"title": str, "side": str},
                self.arrange,
                confirm=True,
            ),
        ]
