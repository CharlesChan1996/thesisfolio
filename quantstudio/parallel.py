"""并行工具：自动决定进程数（同时考虑 CPU 线程数和可用内存）

Windows 没有 fork，每个子进程都要单独装一份数据，所以内存经常比 CPU 先成为瓶颈。
自动模式：进程数 = min(CPU线程数 - 2, (可用内存 - 预留) / 单进程内存, 上限)
环境变量可强制指定（优先级最高）：BACKTEST_MAX_WORKERS（回测/优化）、QS_IMPORT_WORKERS（导入）
"""
from __future__ import annotations

import ctypes
import os


def cpu_threads() -> int:
    return os.cpu_count() or 4


def _psutil():
    try:
        import psutil
        return psutil
    except Exception:
        return None


def _win_memstatus():
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(st)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
    return st


def mem_total_gb() -> float | None:
    ps = _psutil()
    if ps:
        return ps.virtual_memory().total / 2**30
    if os.name == "nt":
        try:
            return _win_memstatus().ullTotalPhys / 2**30
        except Exception:
            return None
    return None


def mem_available_gb() -> float | None:
    ps = _psutil()
    if ps:
        return ps.virtual_memory().available / 2**30
    if os.name == "nt":
        try:
            return _win_memstatus().ullAvailPhys / 2**30
        except Exception:
            return None
    return None


def process_rss_gb() -> float | None:
    ps = _psutil()
    if ps:
        return ps.Process().memory_info().rss / 2**30
    return None


def resolve_workers(
    configured: int | None = 0,
    cap: int | None = None,
    per_task_gb: float | None = None,
    reserve_gb: float = 6.0,
    default_cap: int | None = None,
    env: str | None = "BACKTEST_MAX_WORKERS",
) -> int:
    """configured>0 或环境变量 = 手动指定（不再按内存裁剪）；否则自动计算"""
    env_value = os.environ.get(env) if env else None
    if env_value:
        try:
            n = int(env_value)
        except ValueError:
            n = 0
    else:
        n = int(configured or 0)

    if n <= 0:
        n = max(1, cpu_threads() - 2)
        if default_cap:
            n = min(n, default_cap)
        if per_task_gb:
            avail = mem_available_gb()
            if avail is not None:
                n = min(n, max(1, int((avail - reserve_gb) // per_task_gb)))

    if cap:
        n = min(n, cap)
    return max(1, n)
