"""Best-effort system telemetry for the web dashboard.

Everything here is cosmetic OS-shell chrome: it never touches cognition.
It reports only what the standard library can obtain honestly (memory,
disk, uptime, platform) and leaves the rest to gentle client-side
sparklines. No third-party dependency is required; every probe degrades
to ``None`` rather than raising.
"""

import ctypes
import platform
import shutil
import time
from pathlib import Path

_START = time.time()


def _windows_memory():
    """(used_bytes, total_bytes) via GlobalMemoryStatusEx, or None."""
    try:

        class _MemStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemStatus()
        status.dwLength = ctypes.sizeof(_MemStatus)
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(
            ctypes.byref(status)
        )
        if not ok:
            return None
        total = status.ullTotalPhys
        used = total - status.ullAvailPhys
        return used, total
    except Exception:  # noqa: BLE001
        return None


def _memory():
    if platform.system() == "Windows":
        result = _windows_memory()
        if result:
            return result
    # POSIX fallback via os.sysconf where available.
    try:
        import os

        page = os.sysconf("SC_PAGE_SIZE")
        total_pages = os.sysconf("SC_PHYS_PAGES")
        avail_pages = os.sysconf("SC_AVPHYS_PAGES")
        total = page * total_pages
        used = page * (total_pages - avail_pages)
        return used, total
    except (ValueError, OSError, AttributeError):
        return None


def _disk():
    try:
        usage = shutil.disk_usage(Path.home().anchor or "/")
        return usage.used, usage.total
    except OSError:
        return None


def _gb(value):
    return round(value / (1024 ** 3), 1)


def _tb(value):
    return round(value / (1024 ** 4), 2)


def _uptime():
    seconds = int(time.time() - _START)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def system_health(engine=None):
    """A read-only telemetry snapshot for the dashboard shell."""
    mem = _memory()
    disk = _disk()

    memory = None
    if mem:
        used, total = mem
        memory = {
            "used_gb": _gb(used),
            "total_gb": _gb(total),
            "percent": round(used / total * 100) if total else None,
        }

    storage = None
    if disk:
        used, total = disk
        storage = {
            "used_tb": _tb(used),
            "total_tb": _tb(total),
            "percent": round(used / total * 100) if total else None,
        }

    engine_name = ""
    if engine is not None:
        try:
            engine_name = engine.session.config.model_for("default")
        except Exception:  # noqa: BLE001
            engine_name = ""

    return {
        "architecture": platform.machine() or "x64",
        "platform": f"{platform.system()} {platform.release()}".strip(),
        "python": platform.python_version(),
        "uptime": _uptime(),
        "engine": engine_name,
        "memory": memory,
        "storage": storage,
        # CPU/GPU/network percentages are not obtainable from the
        # standard library reliably; the client renders these as gentle
        # cosmetic sparklines around a nominal idle load.
    }
