#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ReAgent installer/uninstaller helper: free the install directory.

Windows cannot overwrite a running exe/dll -> NSIS shows
"Cannot open file for writing" and aborts the installation.

This helper (pure stdlib + ctypes, no PowerShell / no WMI) does three things:

  --kill     Terminate every process whose image path is inside <target>.
             Catches orphans such as bash.exe / python.exe / node.exe that do
             not listen on any port (port based cleanup cannot see them).
  --unlock   Scan <target> for exe/dll/jar/node files that are still locked and
             rename them to *.reagent-old. A running image CAN be renamed on
             NTFS, so the installer can then write a fresh copy even when the
             holder cannot be killed (other session / elevated / antivirus).
  --cleanup  Remove *.reagent-old leftovers from a previous run.

Usage:
  python killbypath.py <target> --kill [--guard 1234,5678]
  python killbypath.py <target> --unlock
  python killbypath.py <target> --cleanup

Output is ASCII only (the console may be GBK), one record per line:
  KILL <pid> <path> / RENAME <path> / LOCKED <path> / KILLED n ...
Exit code is always 0 unless arguments are wrong; failures never abort install.
"""

import ctypes
import ctypes.wintypes as wt
import os
import sys

PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
OPEN_EXISTING = 3
ERROR_SHARING_VIOLATION = 32
ERROR_LOCK_VIOLATION = 33
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
SUFFIX = '.reagent-old'
# 需要「被锁就改名」的扩展名。只保留真正会被进程加载/写入的二进制与字节码：
#   .pyc / .pyd 必须包含 —— 内置 Python(模型服务) 运行时会加载/生成它们，
#   只覆盖 exe/dll/jar/node 时，覆盖安装会卡在
#   「不能打开要写入的文件: runtime\py311\...pyc」。
#   注意：不要把 .js/.json/.map 之类放进来 —— 那会让本脚本对 node_modules
#   几万个文件逐个试写，配合杀软拦截会让安装卡住好几分钟。
TARGET_EXT = ('.exe', '.dll', '.pyd', '.jar', '.node', '.pyc')

_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_psapi = ctypes.WinDLL('psapi', use_last_error=True)

_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.CloseHandle.restype = wt.BOOL
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.QueryFullProcessImageNameW.restype = wt.BOOL
_k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.TerminateProcess.restype = wt.BOOL
_k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
_k32.CreateFileW.restype = wt.HANDLE
_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
_psapi.EnumProcesses.restype = wt.BOOL
_psapi.EnumProcesses.argtypes = [ctypes.POINTER(wt.DWORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]


def _valid(handle):
    return bool(handle) and handle != INVALID_HANDLE_VALUE


def _all_pids():
    arr = (wt.DWORD * 8192)()
    used = wt.DWORD(0)
    if not _psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(used)):
        return []
    count = used.value // ctypes.sizeof(wt.DWORD)
    return [arr[i] for i in range(count)]


def _image_path(pid):
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not _valid(handle):
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wt.DWORD(32768)
        if _k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        _k32.CloseHandle(handle)


def _terminate(pid):
    handle = _k32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not _valid(handle):
        return False
    try:
        return bool(_k32.TerminateProcess(handle, 1))
    finally:
        _k32.CloseHandle(handle)


def _walk_files(root, exts):
    """Yield files whose name ends with one of exts, skipping junctions/symlinks."""
    for base, dirs, files in os.walk(root):
        keep = []
        for name in dirs:
            full = os.path.join(base, name)
            try:
                attrs = os.stat(full, follow_symlinks=False).st_file_attributes
            except (OSError, AttributeError):
                continue
            if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
                continue          # app\extensions\node_modules -> runtime\pi (junction)
            keep.append(name)
        dirs[:] = keep
        for name in files:
            if name.lower().endswith(exts):
                yield os.path.join(base, name)


def _is_locked(path):
    """True when a write-open fails with ERROR_SHARING_VIOLATION.

    os.open() is not used here: the CRT maps both ERROR_ACCESS_DENIED and
    ERROR_SHARING_VIOLATION to EACCES (errno 13), so it cannot tell
    "in use" from "read-only". CreateFileW gives the real Win32 error code.
    Sharing mode FILE_SHARE_READ mirrors what the installer needs
    (readers may keep the file open, a process that denies write blocks us).
    """
    ctypes.set_last_error(0)
    handle = _k32.CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)
    if _valid(handle):
        _k32.CloseHandle(handle)
        return False
    return ctypes.get_last_error() in (ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION)


def cmd_kill(target, guard):
    prefix = os.path.normcase(os.path.abspath(target)).rstrip('\\') + '\\'
    me = os.getpid()
    killed = 0
    for pid in _all_pids():
        if pid <= 4 or pid == me or pid in guard:
            continue
        path = _image_path(pid)
        if not path:
            continue
        low = os.path.normcase(path)
        if not low.startswith(prefix):
            continue
        if _terminate(pid):
            killed += 1
            print('KILL %d %s' % (pid, path))
    print('KILLED %d' % killed)


def cmd_unlock(target):
    # Skip the helper's own runtime directory: python.exe and the DLLs loaded by this
    # very process are "locked" by us, and those handles disappear as soon as the
    # helper exits (NSIS extracts right after). Renaming them would only leave junk.
    own_dir = os.path.normcase(os.path.dirname(os.path.abspath(sys.executable or '')))
    own_dir = own_dir.rstrip('\\') + '\\'
    locked = renamed = 0
    for path in _walk_files(target, TARGET_EXT):
        if path.lower().endswith(SUFFIX):
            continue
        if os.path.normcase(os.path.abspath(path)).startswith(own_dir):
            continue
        if not _is_locked(path):
            continue
        locked += 1
        dst = path + SUFFIX
        try:
            if os.path.exists(dst):
                os.remove(dst)
            os.rename(path, dst)
            renamed += 1
            print('RENAME %s' % path)
        except OSError:
            print('LOCKED %s' % path)
    print('LOCKED %d RENAMED %d' % (locked, renamed))


def cmd_cleanup(target):
    removed = 0
    for path in _walk_files(target, (SUFFIX,)):
        try:
            os.remove(path)
            removed += 1
        except OSError:
            pass          # still in use (renamed from a previous run) -> keep
    print('CLEANED %d' % removed)


def main(argv):
    try:
        sys.stdout.reconfigure(errors='replace')
    except Exception:
        pass
    if len(argv) < 3:
        print('usage: killbypath.py <target> --kill|--unlock|--cleanup [--guard pids]')
        return 2
    target = argv[1]
    mode = argv[2]
    guard = set()
    if '--guard' in argv:
        idx = argv.index('--guard')
        if idx + 1 < len(argv):
            for part in argv[idx + 1].replace(';', ',').split(','):
                part = part.strip()
                if part.isdigit():
                    guard.add(int(part))
    if not os.path.isdir(target):
        print('TARGET-MISSING %s' % target)
        return 0
    if mode in ('--kill', 'kill'):
        cmd_kill(target, guard)
    elif mode in ('--unlock', 'unlock'):
        cmd_unlock(target)
    elif mode in ('--cleanup', 'cleanup'):
        cmd_cleanup(target)
    else:
        print('UNKNOWN-MODE %s' % mode)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
