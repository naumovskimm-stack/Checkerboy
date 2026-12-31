"""Files dropped onto the window from Windows Explorer. Uses only what is in Windows: the shell sends WM_DROPFILES to a window that accepts files."""
import ctypes
from ctypes import wintypes as w
WM_DROPFILES, WM_COPYDATA, GWLP_WNDPROC = 0x233, 0x4A, -4
OURS, NAME = 0x43484B52, 'Checkerboy window'        # the same in launcher.cs
PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
user, shell = ctypes.WinDLL('user32'), ctypes.WinDLL('shell32')        # our own copies, so these types touch nobody else
user.SetWindowLongPtrW.argtypes = w.HWND, ctypes.c_int, PROC; user.SetWindowLongPtrW.restype = ctypes.c_void_p
user.CallWindowProcW.argtypes = ctypes.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM; user.CallWindowProcW.restype = ctypes.c_ssize_t
user.IsWindowEnabled.argtypes = w.HWND,
shell.DragQueryFileW.argtypes = ctypes.c_void_p, w.UINT, w.LPWSTR, w.UINT; shell.DragQueryPoint.argtypes = ctypes.c_void_p, ctypes.POINTER(w.POINT)
shell.DragFinish.argtypes = ctypes.c_void_p,; shell.DragFinish.restype = None; shell.DragAcceptFiles.argtypes = w.HWND, w.BOOL; shell.DragAcceptFiles.restype = None
user.SetPropW.argtypes = w.HWND, w.LPCWSTR, w.HANDLE; user.RemovePropW.argtypes = w.HWND, w.LPCWSTR
_keep = []         # Windows calls these until the program ends


class Sent(ctypes.Structure): _fields_ = ('kind', ctypes.c_size_t), ('size', w.DWORD), ('data', ctypes.c_void_p)


def accept(hwnd, got, later):
    """got(paths, y) is called for each drop, y in pixels from the top of the window. It runs inside a Windows message, so it must not touch tkinter.
    later(paths): the program was started a second time with these files; that start only hands them over (launcher.cs)."""
    def proc(h, msg, wp, lp):
        if msg == WM_COPYDATA and lp:
            s = Sent.from_address(lp)
            if s.kind == OURS: later([p for p in ctypes.wstring_at(s.data, s.size // 2).split('\n') if p] if s.data else []); return 1
        if msg != WM_DROPFILES: return user.CallWindowProcW(old, h, msg, wp, lp)
        try: got(*_read(wp))
        finally: shell.DragFinish(wp)
        return 0
    cb = PROC(proc); _keep.append(cb); old = user.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, cb)
    if not old: raise ctypes.WinError()


def _read(h):
    paths = []; at = w.POINT(); shell.DragQueryPoint(h, ctypes.byref(at))
    for i in range(shell.DragQueryFileW(h, 0xFFFFFFFF, None, 0)): b = ctypes.create_unicode_buffer(shell.DragQueryFileW(h, i, None, 0) + 1); shell.DragQueryFileW(h, i, b, len(b)); paths.append(b.value)
    return paths, at.y


def show(top, hwnd): user.SetPropW(top, NAME, hwnd)             # from now on a second start finds this window
def hide(top): user.RemovePropW(top, NAME)                       # closing: a second start waits for the end and then opens a new one
def allow(hwnd, yes): shell.DragAcceptFiles(hwnd, yes)          # off: the mouse shows "not allowed"
def enabled(hwnd): return bool(user.IsWindowEnabled(hwnd))      # off while one of our own message or file windows is open
