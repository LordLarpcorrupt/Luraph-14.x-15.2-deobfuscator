"""How much memory this process may really use.

In a container (Railway, Docker) the kernel still reports the HOST's RAM through /proc/meminfo and
sysconf, while the container is killed at its cgroup limit. Everything that sized itself from the
host's RAM (the memory caps, the number of parallel attempts) was therefore far too generous
there. total_mb() is the smaller of the two.
"""
import os


def _cgroup_limit():
    """The container's memory limit in bytes, or None."""
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(path) as handle:
                text = handle.read().strip()
        except OSError:
            continue
        if text.isdigit() and int(text) < (1 << 60):        # "max" / a huge number means no limit
            return int(text)
    return None


def in_container():
    """True when a cgroup memory limit applies: the kernel enforces it, so address-space caps (RLIMIT_AS)
    are not needed and actively hurt (each worker thread reserves a 256 MB stack of address space)."""
    return _cgroup_limit() is not None


def host_mb():
    """Physical RAM of the machine (None if unknown)."""
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return int(st.ullTotalPhys >> 20)
            return None
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") >> 20)
    except Exception:
        return None


def total_mb():
    """The memory this process can use: the host's RAM, or the container's limit if that is lower."""
    host = host_mb()
    limit = _cgroup_limit()
    if limit:
        limit_mb = limit >> 20
        return min(host, limit_mb) if host else limit_mb
    return host


def total_gb(default=16.0):
    mb = total_mb()
    return mb / 1024 if mb else default
