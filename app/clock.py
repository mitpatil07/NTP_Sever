"""Precise PC clock: read with ~100 ns resolution, step with sub-millisecond precision.

Python's time.time() on Windows can be limited to ~15 ms steps, and the classic
SetSystemTime() API only takes whole milliseconds.  This module uses
GetSystemTimePreciseAsFileTime() to read and NtSetSystemTime() (100 ns units)
to set the clock, which is what makes millisecond-level matching possible.
"""
import ctypes
import os
import time
from datetime import datetime, timezone

IS_WINDOWS = os.name == "nt"
_EPOCH_DIFF_100NS = 116444736000000000   # 1601-01-01 -> 1970-01-01 in 100 ns ticks
_priv_enabled = False


def begin_high_resolution():
    """Ask Windows for a 1 ms timer tick and a slightly higher priority."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.WinDLL("winmm").timeBeginPeriod(1)
        k32 = ctypes.WinDLL("kernel32")
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00008000)  # ABOVE_NORMAL
    except Exception:
        pass


def _enable_systime_privilege():
    global _priv_enabled
    if _priv_enabled:
        return
    from ctypes import wintypes

    class Luid(ctypes.Structure):
        _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

    class LuidAttr(ctypes.Structure):
        _fields_ = [("Luid", Luid), ("Attributes", wintypes.DWORD)]

    class TokenPriv(ctypes.Structure):
        _fields_ = [("Count", wintypes.DWORD), ("Privileges", LuidAttr * 1)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                     ctypes.POINTER(wintypes.HANDLE)]
    adv.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR,
                                          ctypes.POINTER(Luid)]
    adv.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL,
                                          ctypes.POINTER(TokenPriv), wintypes.DWORD,
                                          ctypes.c_void_p, ctypes.c_void_p]
    token = wintypes.HANDLE()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0020 | 0x0008,
                                ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        luid = Luid()
        if not adv.LookupPrivilegeValueW(None, "SeSystemtimePrivilege", ctypes.byref(luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        priv = TokenPriv(1, (LuidAttr * 1)(LuidAttr(luid, 0x00000002)))
        ctypes.set_last_error(0)
        adv.AdjustTokenPrivileges(token, False, ctypes.byref(priv), 0, None, None)
        if ctypes.get_last_error() == 1300:   # ERROR_NOT_ALL_ASSIGNED
            raise PermissionError("Run as Administrator to change the system time.")
    finally:
        k32.CloseHandle(token)
    _priv_enabled = True


class SystemClock:
    """The real PC clock. now() returns Unix seconds as a float."""

    def __init__(self):
        self._precise = None
        if IS_WINDOWS:
            try:
                fn = ctypes.WinDLL("kernel32").GetSystemTimePreciseAsFileTime
                fn.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
                fn.restype = None
                self._precise = fn
            except (AttributeError, OSError):
                self._precise = None

    def _filetime(self):
        if self._precise:
            ft = ctypes.c_uint64()
            self._precise(ctypes.byref(ft))
            return ft.value
        return int(time.time() * 10_000_000) + _EPOCH_DIFF_100NS

    def now(self):
        if self._precise:
            return (self._filetime() - _EPOCH_DIFF_100NS) / 10_000_000
        return time.time()

    def step(self, delta_s):
        """Move the clock by delta_s seconds (positive = forward)."""
        if not IS_WINDOWS:
            raise OSError("Changing the system clock is only supported on Windows.")
        _enable_systime_privilege()
        new_ft = self._filetime() + int(round(delta_s * 10_000_000))
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtSetSystemTime.argtypes = [ctypes.POINTER(ctypes.c_int64),
                                          ctypes.POINTER(ctypes.c_int64)]
        ntdll.NtSetSystemTime.restype = ctypes.c_long
        if ntdll.NtSetSystemTime(ctypes.byref(ctypes.c_int64(new_ft)), None) == 0:
            return
        self._step_fallback((new_ft - _EPOCH_DIFF_100NS) / 10_000_000)

    @staticmethod
    def _step_fallback(unix_time):
        """Whole-millisecond fallback if NtSetSystemTime is refused."""
        from ctypes import wintypes

        class SystemTime(ctypes.Structure):
            _fields_ = [(n, wintypes.WORD) for n in (
                "wYear", "wMonth", "wDayOfWeek", "wDay",
                "wHour", "wMinute", "wSecond", "wMilliseconds")]

        u = datetime.fromtimestamp(unix_time, timezone.utc)
        st = SystemTime(u.year, u.month, (u.weekday() + 1) % 7, u.day,
                        u.hour, u.minute, u.second, u.microsecond // 1000)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.SetSystemTime.argtypes = [ctypes.POINTER(SystemTime)]
        if not k32.SetSystemTime(ctypes.byref(st)):
            raise ctypes.WinError(ctypes.get_last_error())
