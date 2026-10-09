"""Minimal Win32 tray icon, popup menu, balloon tips and global hotkey (ctypes only).

No UI toolkit: a hidden window receives tray and hotkey messages, and all
drawing is done by the shell. Idle cost is one blocked GetMessage call.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_NULL = 0x0000
WM_COMMAND = 0x0111
WM_HOTKEY = 0x0312
WM_CONTEXTMENU = 0x007B
WM_USER = 0x0400
WM_APP = 0x8000
NIN_SELECT = WM_USER + 0
NIN_KEYSELECT = NIN_SELECT | 0x1

NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 0x1, 0x2, 0x4, 0x10, 0x80
NIIF_INFO, NIIF_NOSOUND = 0x1, 0x10
NOTIFYICON_VERSION_4 = 4

MF_STRING, MF_GRAYED, MF_CHECKED, MF_POPUP, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x10, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

IMAGE_ICON, LR_LOADFROMFILE, LR_DEFAULTSIZE = 1, 0x10, 0x40
MB_OK, MB_YESNO, MB_ICONINFORMATION, MB_ICONWARNING, MB_ICONERROR = 0x0, 0x4, 0x40, 0x30, 0x10
IDYES = 6
ERROR_ALREADY_EXISTS = 183


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wt.HICON),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HICON),
    ]


def _proto(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


DefWindowProcW = _proto(user32, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
RegisterClassExW = _proto(user32, "RegisterClassExW", wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
CreateWindowExW = _proto(user32, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                         ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
DestroyWindow = _proto(user32, "DestroyWindow", wt.BOOL, wt.HWND)
GetMessageW = _proto(user32, "GetMessageW", wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
TranslateMessage = _proto(user32, "TranslateMessage", wt.BOOL, ctypes.POINTER(wt.MSG))
DispatchMessageW = _proto(user32, "DispatchMessageW", LRESULT, ctypes.POINTER(wt.MSG))
PostMessageW = _proto(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
PostQuitMessage = _proto(user32, "PostQuitMessage", None, ctypes.c_int)
RegisterWindowMessageW = _proto(user32, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR)
FindWindowW = _proto(user32, "FindWindowW", wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
CreatePopupMenu = _proto(user32, "CreatePopupMenu", wt.HMENU)
AppendMenuW = _proto(user32, "AppendMenuW", wt.BOOL, wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR)
DestroyMenu = _proto(user32, "DestroyMenu", wt.BOOL, wt.HMENU)
TrackPopupMenu = _proto(user32, "TrackPopupMenu", wt.BOOL, wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, wt.HWND, wt.LPVOID)
SetForegroundWindow = _proto(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
GetCursorPos = _proto(user32, "GetCursorPos", wt.BOOL, ctypes.POINTER(wt.POINT))
RegisterHotKey = _proto(user32, "RegisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int, wt.UINT, wt.UINT)
UnregisterHotKey = _proto(user32, "UnregisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int)
LoadImageW = _proto(user32, "LoadImageW", wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int,
                    ctypes.c_int, wt.UINT)
DestroyIcon = _proto(user32, "DestroyIcon", wt.BOOL, wt.HICON)
MessageBoxW = _proto(user32, "MessageBoxW", ctypes.c_int, wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT)
Shell_NotifyIconW = _proto(shell32, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
GetModuleHandleW = _proto(kernel32, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
CreateMutexW = _proto(kernel32, "CreateMutexW", wt.HANDLE, wt.LPVOID, wt.BOOL, wt.LPCWSTR)


def message_box(text: str, title: str = "OpenSong", flags: int = MB_OK | MB_ICONINFORMATION) -> int:
    return MessageBoxW(None, text, title, flags)


def single_instance(name: str) -> bool:
    """True if this is the only process holding the named mutex."""
    handle = CreateMutexW(None, False, name)
    single_instance._handle = handle  # keep it alive for the process lifetime
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def close_running(window_class: str) -> bool:
    """Ask a running instance (found by window class) to quit."""
    hwnd = FindWindowW(window_class, None)
    if hwnd:
        PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return bool(hwnd)


def load_icon(path: str, size: int = 0) -> int:
    flags = LR_LOADFROMFILE | (0 if size else LR_DEFAULTSIZE)
    return LoadImageW(None, path, IMAGE_ICON, size, size, flags) or 0


class MenuItem:
    def __init__(self, text: str = "", action=None, checked: bool = False, enabled: bool = True,
                 submenu: list["MenuItem"] | None = None, separator: bool = False):
        self.text, self.action, self.checked, self.enabled = text, action, checked, enabled
        self.submenu, self.separator = submenu, separator


SEPARATOR = MenuItem(separator=True)


class TrayWindow:
    """Owns the hidden window, the tray icon and the message loop.

    ``on_click``, ``on_hotkey``, ``on_wake`` and ``build_menu`` are set by the
    app; all of them run on the UI thread.
    """

    CALLBACK = WM_APP + 1
    WAKE = WM_APP + 2
    HOTKEY_ID = 1

    def __init__(self, class_name: str):
        self.class_name = class_name
        self.on_click = lambda: None
        self.on_hotkey = lambda: None
        self.on_wake = lambda: None
        self.build_menu = lambda: []
        self._icon = 0
        self._tip = ""
        self._wndproc = WNDPROC(self._proc)  # keep a reference
        self._taskbar_created = RegisterWindowMessageW("TaskbarCreated")
        hinst = GetModuleHandleW(None)
        wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=self._wndproc,
                         hInstance=hinst, lpszClassName=class_name)
        if not RegisterClassExW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = CreateWindowExW(0, class_name, class_name, 0, 0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

    # Tray icon

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        return nid

    def show(self, icon: int, tip: str) -> None:
        self._icon, self._tip = icon, tip
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        nid.uCallbackMessage = self.CALLBACK
        nid.hIcon = icon
        nid.szTip = tip[:127]
        Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        nid.uVersion = NOTIFYICON_VERSION_4
        Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))

    def update(self, icon: int | None = None, tip: str | None = None) -> None:
        if icon is not None:
            self._icon = icon
        if tip is not None:
            self._tip = tip
        nid = self._nid(NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        nid.hIcon = self._icon
        nid.szTip = self._tip[:127]
        Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def balloon(self, title: str, text: str) -> None:
        nid = self._nid(NIF_INFO)
        nid.szInfoTitle = title[:63]
        nid.szInfo = text[:255]
        nid.dwInfoFlags = NIIF_INFO | NIIF_NOSOUND
        Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def hide(self) -> None:
        Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))

    # Hotkey

    def register_hotkey(self, modifiers: int, vk: int) -> bool:
        return bool(RegisterHotKey(self.hwnd, self.HOTKEY_ID, modifiers | MOD_NOREPEAT, vk))

    def unregister_hotkey(self) -> None:
        UnregisterHotKey(self.hwnd, self.HOTKEY_ID)

    # Cross-thread

    def wake(self) -> None:
        """Safe from any thread: runs ``on_wake`` on the UI thread."""
        PostMessageW(self.hwnd, self.WAKE, 0, 0)

    def close(self) -> None:
        PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # Menu

    def _append(self, hmenu, items: list[MenuItem], actions: dict) -> None:
        for item in items:
            if item.separator:
                AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                continue
            flags = MF_STRING | (MF_CHECKED if item.checked else 0) | (0 if item.enabled else MF_GRAYED)
            if item.submenu is not None:
                sub = CreatePopupMenu()
                self._append(sub, item.submenu, actions)
                AppendMenuW(hmenu, flags | MF_POPUP, sub, item.text)
            else:
                cmd = len(actions) + 1
                actions[cmd] = item.action
                AppendMenuW(hmenu, flags, cmd, item.text)

    def popup_menu(self) -> None:
        actions: dict[int, object] = {}
        hmenu = CreatePopupMenu()
        self._append(hmenu, self.build_menu(), actions)
        pt = wt.POINT()
        GetCursorPos(ctypes.byref(pt))
        SetForegroundWindow(self.hwnd)
        cmd = TrackPopupMenu(hmenu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None)
        PostMessageW(self.hwnd, WM_NULL, 0, 0)
        DestroyMenu(hmenu)
        action = actions.get(cmd)
        if action:
            action()

    # Loop

    def _proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == self.CALLBACK:
                # NOTIFYICON_VERSION_4: a left click arrives as NIN_SELECT (after
                # WM_LBUTTONUP) and a right click as WM_CONTEXTMENU (after
                # WM_RBUTTONUP), so only the NIN_/CONTEXTMENU events are used.
                event = lparam & 0xFFFF
                if event in (NIN_SELECT, NIN_KEYSELECT):
                    self.on_click()
                elif event == WM_CONTEXTMENU:
                    self.popup_menu()
                return 0
            if msg == WM_HOTKEY:
                self.on_hotkey()
                return 0
            if msg == self.WAKE:
                self.on_wake()
                return 0
            if msg == self._taskbar_created:  # explorer restarted
                self.show(self._icon, self._tip)
                return 0
            if msg == WM_CLOSE:
                DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self.hide()
                self.unregister_hotkey()
                PostQuitMessage(0)
                return 0
        except Exception:  # never let an exception unwind through the window procedure
            import logging

            logging.getLogger(__name__).exception("window procedure error")
            return 0
        return DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self) -> None:
        msg = wt.MSG()
        while GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            TranslateMessage(ctypes.byref(msg))
            DispatchMessageW(ctypes.byref(msg))
