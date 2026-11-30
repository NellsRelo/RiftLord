"""Windows Job Objects for Rift Lord's background children: the Windows side of what Linux
gives them with RLIMIT_AS and PR_SET_PDEATHSIG.

    proc = subprocess.Popen(argv, ...)
    winjob.contain(proc, memory_limit=3 << 30)    # False off Windows or when refused

A contained child, and every process it starts afterwards, is killed when the job's handle
closes: when this process ends, however it ends, or when the child itself ends (a thread
waits for it), which takes anything it left running along. `memory_limit` caps the memory
each of those processes may commit (bytes); an allocation past it fails, as under RLIMIT_AS.

The child runs for a moment before it is put in the job (Popen cannot start it suspended).
Rift Lord's children are Python processes that start nothing that early.
"""

import os
import threading

WINDOWS = os.name == 'nt'

#: JOBOBJECTINFOCLASS JobObjectExtendedLimitInformation.
_EXTENDED_LIMITS = 9
_KILL_ON_JOB_CLOSE = 0x2000
_PROCESS_MEMORY = 0x0100
#: A crash ends the process instead of waiting on Windows Error Reporting's dialog.
_DIE_ON_UNHANDLED_EXCEPTION = 0x0400
_PROCESS_SET_QUOTA, _PROCESS_TERMINATE = 0x0100, 0x0001

_API = []


def _api():
    """kernel32 with typed functions, and the limit structure, or None."""
    if not _API:
        got = None
        if WINDOWS:
            try:
                import ctypes
                from ctypes import wintypes

                class Basic(ctypes.Structure):
                    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64),
                                ('PerJobUserTimeLimit', ctypes.c_int64),
                                ('LimitFlags', wintypes.DWORD),
                                ('MinimumWorkingSetSize', ctypes.c_size_t),
                                ('MaximumWorkingSetSize', ctypes.c_size_t),
                                ('ActiveProcessLimit', wintypes.DWORD),
                                ('Affinity', ctypes.c_size_t),
                                ('PriorityClass', wintypes.DWORD),
                                ('SchedulingClass', wintypes.DWORD)]

                class Io(ctypes.Structure):
                    _fields_ = [(n, ctypes.c_uint64) for n in (
                        'ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                        'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]

                class Extended(ctypes.Structure):
                    _fields_ = [('BasicLimitInformation', Basic), ('IoInfo', Io),
                                ('ProcessMemoryLimit', ctypes.c_size_t),
                                ('JobMemoryLimit', ctypes.c_size_t),
                                ('PeakProcessMemoryUsed', ctypes.c_size_t),
                                ('PeakJobMemoryUsed', ctypes.c_size_t)]

                k = ctypes.WinDLL('kernel32', use_last_error=True)
                k.CreateJobObjectW.restype = wintypes.HANDLE
                k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
                k.SetInformationJobObject.restype = wintypes.BOOL
                k.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int,
                                                      ctypes.c_void_p, wintypes.DWORD)
                k.OpenProcess.restype = wintypes.HANDLE
                k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
                k.AssignProcessToJobObject.restype = wintypes.BOOL
                k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
                k.CloseHandle.restype = wintypes.BOOL
                k.CloseHandle.argtypes = (wintypes.HANDLE,)
                got = (ctypes, k, Extended)
            except (ImportError, OSError, AttributeError):
                got = None
        _API.append(got)
    return _API[0]


def contain(proc, memory_limit=None):
    """Put the running `proc` in a new job killed when this process or `proc` ends, with a
    per-process memory ceiling when `memory_limit` is given. True, or False (off Windows, or
    when Windows refuses: the child then runs as before)."""
    api = _api()
    if api is None or proc.poll() is not None:
        return False
    ctypes, k, Extended = api
    job = k.CreateJobObjectW(None, None)
    if not job:
        return False
    info = Extended()
    flags = _KILL_ON_JOB_CLOSE | _DIE_ON_UNHANDLED_EXCEPTION
    if memory_limit:
        flags |= _PROCESS_MEMORY
        info.ProcessMemoryLimit = int(memory_limit)
    info.BasicLimitInformation.LimitFlags = flags
    handle = None
    try:
        if not k.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(info),
                                         ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error())
        handle = k.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, proc.pid)
        if not handle or not k.AssignProcessToJobObject(job, handle):
            raise OSError(ctypes.get_last_error())
    except OSError:
        k.CloseHandle(job)
        return False
    finally:
        if handle:
            k.CloseHandle(handle)

    def reap():
        proc.wait()
        k.CloseHandle(job)
    threading.Thread(target=reap, name='winjob-%d' % proc.pid, daemon=True).start()
    return True
