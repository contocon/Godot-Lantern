"""Narrow child environments and lifetime management for local rehearsals."""

from __future__ import annotations

import os
import subprocess
import time
from contextlib import contextmanager

# Never inherit the whole parent environment. In particular, credentials, proxies,
# plugin search paths and interpreter startup options stay out of child processes.
_ALLOWED = frozenset(
    [
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATH",
        "PATHEXT",
        "SYSTEMDRIVE",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "COMMONPROGRAMW6432",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "APPDATA",
        "LOCALAPPDATA",
        "USERPROFILE",
        "HOME",
        "TEMP",
        "TMP",
        "DOTNET_CLI_HOME",
        "DOTNET_BUNDLE_EXTRACT_BASE_DIR",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "LANG",
        "LC_ALL",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
    ]
)


def safe_env(source=None):
    """Allow only OS, runtime and profile settings. Add probe options separately."""
    source = os.environ if source is None else source
    env = {k: v for k, v in source.items() if k.upper() in _ALLOWED}
    if os.name == "nt":
        windows = os.environ["SystemRoot"]
        env["PATH"] = os.pathsep.join([os.path.join(windows, "System32"), windows])
        env["PATHEXT"] = ".EXE;.COM"
    return env


def launch_flags():
    # Assign the suspended process to our own job before it can start descendants.
    return subprocess.CREATE_NO_WINDOW | 0x00000004 if os.name == "nt" else 0


if os.name == "nt":
    import ctypes as ct
    from ctypes import wintypes as wt

    _kernel = ct.WinDLL("kernel32", use_last_error=True)
    _HANDLE = wt.HANDLE
    _DWORD = wt.DWORD

    def _api(name, result, *args):
        fn = getattr(_kernel, name)
        fn.argtypes = args
        fn.restype = result
        return fn

    class _ThreadEntry(ct.Structure):
        _fields_ = [
            ("size", _DWORD),
            ("usage", _DWORD),
            ("thread", _DWORD),
            ("owner", _DWORD),
            ("priority", wt.LONG),
            ("delta", wt.LONG),
            ("flags", _DWORD),
        ]

    class _Limits(ct.Structure):
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("process_time", ct.c_int64),
            ("job_time", ct.c_int64),
            ("flags", _DWORD),
            ("min_ws", ct.c_size_t),
            ("max_ws", ct.c_size_t),
            ("active", _DWORD),
            ("affinity", ct.c_size_t),
            ("priority", _DWORD),
            ("scheduling", _DWORD),
            ("io", ct.c_uint64 * 6),
            ("memory", ct.c_size_t * 4),
        ]

    class _Accounting(ct.Structure):
        _fields_ = [
            ("times", ct.c_int64 * 4),
            ("faults", _DWORD),
            ("total", _DWORD),
            ("active", _DWORD),
            ("terminated", _DWORD),
        ]

    _create = _api("CreateJobObjectW", _HANDLE, wt.LPVOID, wt.LPCWSTR)
    _assign = _api("AssignProcessToJobObject", wt.BOOL, _HANDLE, _HANDLE)
    _set = _api(
        "SetInformationJobObject", wt.BOOL, _HANDLE, ct.c_int, wt.LPVOID, _DWORD
    )
    _query = _api(
        "QueryInformationJobObject",
        wt.BOOL,
        _HANDLE,
        ct.c_int,
        wt.LPVOID,
        _DWORD,
        wt.LPVOID,
    )
    _stop = _api("TerminateJobObject", wt.BOOL, _HANDLE, wt.UINT)
    _close = _api("CloseHandle", wt.BOOL, _HANDLE)
    _snapshot = _api("CreateToolhelp32Snapshot", _HANDLE, _DWORD, _DWORD)
    _first = _api("Thread32First", wt.BOOL, _HANDLE, ct.POINTER(_ThreadEntry))
    _next = _api("Thread32Next", wt.BOOL, _HANDLE, ct.POINTER(_ThreadEntry))
    _open = _api("OpenThread", _HANDLE, _DWORD, wt.BOOL, _DWORD)
    _owner = _api("GetProcessIdOfThread", _DWORD, _HANDLE)
    _resume = _api("ResumeThread", _DWORD, _HANDLE)

    def _resume_child(pid):
        # Popen retains the process handle but closes the primary thread handle.
        snapshot = _snapshot(4, 0)  # TH32CS_SNAPTHREAD
        if snapshot == _HANDLE(-1).value:
            raise ct.WinError(ct.get_last_error())
        try:
            entry = _ThreadEntry()
            entry.size = ct.sizeof(entry)
            more = _first(snapshot, ct.byref(entry))
            while more:
                if entry.owner == pid:
                    # THREAD_QUERY_LIMITED_INFORMATION | THREAD_SUSPEND_RESUME
                    thread = _open(0x0802, False, entry.thread)
                    if not thread:
                        raise ct.WinError(ct.get_last_error())
                    try:
                        if _owner(thread) != pid:
                            raise RuntimeError("Child thread ownership changed")
                        if _resume(thread) == 0xFFFFFFFF:
                            raise ct.WinError(ct.get_last_error())
                        return
                    finally:
                        _close(thread)
                entry.size = ct.sizeof(entry)
                more = _next(snapshot, ct.byref(entry))
            raise RuntimeError("Child startup thread missing")
        finally:
            _close(snapshot)

    def _attach(proc, suspended):
        job = _create(None, None)
        if not job:
            raise ct.WinError(ct.get_last_error())
        try:
            limits = _Limits()
            limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not _set(job, 9, ct.byref(limits), ct.sizeof(limits)):
                raise ct.WinError(ct.get_last_error())
            if not _assign(job, int(proc._handle)):
                raise ct.WinError(ct.get_last_error())
            if suspended:
                _resume_child(proc.pid)
            return job
        except BaseException:
            _close(job)
            raise

    def _finish(job, proc):
        # Wait for file handles held by descendants to close before deleting
        # the temporary project. The private job contains only this launch.
        try:
            info = _Accounting()
            grace = time.monotonic() + (2.0 if proc.poll() == 0 else 0)
            deadline = grace + 5
            stopped = False
            while True:
                if not _query(job, 1, ct.byref(info), ct.sizeof(info), None):
                    raise ct.WinError(ct.get_last_error())
                if not info.active:
                    return
                if not stopped and time.monotonic() >= grace:
                    proc._lantern_forced = True
                    if not _stop(job, 1):
                        raise ct.WinError(ct.get_last_error())
                    stopped = True
                if time.monotonic() >= deadline:
                    raise TimeoutError("等待子进程退出超时 / Child cleanup timed out")
                time.sleep(0.02)
        finally:
            _close(job)


@contextmanager
def managed(proc, *, suspended=False):
    """Nest immediately inside Popen. Test doubles have no Windows process handle."""
    job = None
    try:
        if os.name == "nt" and hasattr(proc, "_handle") and proc.poll() is None:
            job = _attach(proc, suspended)
        yield proc
    finally:
        if job is not None:
            _finish(job, proc)
        elif proc.poll() is None:
            proc.kill()
