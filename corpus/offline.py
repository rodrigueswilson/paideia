"""Process-level guard that refuses outbound network connections during conversion.

Docling runs with ``enable_remote_services=False`` and the Hugging Face offline
flags. This guard turns "should not connect" into "cannot connect": while it is
active, every attempt to resolve a host name or open an IP connection raises
``NetworkBlocked`` and is counted, so a conversion that tries to reach the
network fails loudly instead of silently succeeding. Local IPC (``AF_UNIX``,
socket pairs) is not affected.
"""

from __future__ import annotations

from contextlib import contextmanager
import socket
import sys


class NetworkBlocked(RuntimeError):
    pass


@contextmanager
def no_network():
    attempts = []
    originals = (socket.socket.connect, socket.socket.connect_ex, socket.create_connection, socket.getaddrinfo)

    def refuse(kind, target):
        attempts.append({"call": kind, "target": repr(target)[:200]})
        raise NetworkBlocked(f"Network access blocked during conversion ({kind})")

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            refuse("connect", address)
        return originals[0](self, address)

    def connect_ex(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            refuse("connect_ex", address)
        return originals[1](self, address)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.create_connection = lambda address, *args, **kwargs: refuse("create_connection", address)
    socket.getaddrinfo = lambda host, *args, **kwargs: refuse("getaddrinfo", host)
    try:
        yield attempts
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.create_connection, socket.getaddrinfo = originals


def peak_memory_bytes() -> int | None:
    """Peak working set of this process (Windows) or peak RSS (POSIX); None if unavailable."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        query = kernel32.K32GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        query.restype = wintypes.BOOL
        if query(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return int(counters.PeakWorkingSetSize)
        return None
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)
