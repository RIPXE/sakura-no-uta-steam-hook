"""Inject texthook.dll into the game process via LoadLibraryW.

Usage: python inject_textractor.py <pid> [path-to-texthook.dll]

Must run under 64-bit Python on Windows: the LoadLibraryW address is taken
from this process's kernel32, which only matches an x64 target.
"""

import ctypes
import struct
import sys
from pathlib import Path


def fail(message):
    print(f"error: {message}", file=sys.stderr)
    return 1


def main(argv):
    if sys.platform != "win32":
        return fail("inject_textractor.py only runs on Windows")
    if struct.calcsize("P") != 8:
        return fail(
            "this injector needs 64-bit Python (the game is x64); "
            f"current Python is {struct.calcsize('P') * 8}-bit: {sys.executable}"
        )
    if len(argv) < 2:
        return fail("usage: python inject_textractor.py <pid> [path-to-texthook.dll]")
    try:
        pid = int(argv[1])
    except ValueError:
        return fail(f"pid must be a number, got {argv[1]!r}")
    if pid <= 0:
        return fail(f"pid must be positive, got {pid}")
    dll = (
        Path(argv[2]).resolve()
        if len(argv) > 2
        else Path(__file__).resolve().parent / "Textractor_260801" / "x64" / "texthook.dll"
    )
    if not dll.is_file():
        return fail(f"DLL not found: {dll}")

    path_bytes = str(dll).encode("utf-16-le") + b"\0\0"
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k.VirtualAllocEx.restype = ctypes.c_void_p
    k.VirtualAllocEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_ulong]
    k.VirtualFreeEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong]
    k.WriteProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k.GetModuleHandleW.restype = ctypes.c_void_p
    k.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    k.GetProcAddress.restype = ctypes.c_void_p
    k.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    k.CreateRemoteThread.restype = ctypes.c_void_p
    k.CreateRemoteThread.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    k.GetExitCodeThread.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]

    rights = 0x0008 | 0x0002 | 0x0020 | 0x0400
    process = k.OpenProcess(rights, False, pid)
    if not process:
        return fail(f"OpenProcess failed for pid {pid}: {ctypes.get_last_error()}")
    remote = None
    thread = None
    wait = None
    try:
        remote = k.VirtualAllocEx(process, None, len(path_bytes), 0x3000, 0x04)
        if not remote:
            return fail(f"VirtualAllocEx failed: {ctypes.get_last_error()}")
        written = ctypes.c_size_t()
        if not k.WriteProcessMemory(process, remote, path_bytes, len(path_bytes), ctypes.byref(written)):
            return fail(f"WriteProcessMemory failed: {ctypes.get_last_error()}")
        if written.value != len(path_bytes):
            return fail(
                f"WriteProcessMemory wrote {written.value} of {len(path_bytes)} bytes"
            )
        kernel32 = k.GetModuleHandleW("kernel32.dll")
        if not kernel32:
            return fail(f"GetModuleHandleW(kernel32.dll) failed: {ctypes.get_last_error()}")
        load_library = k.GetProcAddress(kernel32, b"LoadLibraryW")
        if not load_library:
            return fail(f"GetProcAddress(LoadLibraryW) failed: {ctypes.get_last_error()}")
        thread_id = ctypes.c_ulong()
        thread = k.CreateRemoteThread(process, None, 0, load_library, remote, 0, ctypes.byref(thread_id))
        if not thread:
            return fail(f"CreateRemoteThread failed: {ctypes.get_last_error()}")
        wait = k.WaitForSingleObject(thread, 15000)
        if wait != 0:
            return fail(
                f"WaitForSingleObject result={wait} error={ctypes.get_last_error()}; "
                f"remote buffer retained at {remote:#x}"
            )
        exit_code = ctypes.c_ulong()
        if not k.GetExitCodeThread(thread, ctypes.byref(exit_code)):
            return fail(f"GetExitCodeThread failed: {ctypes.get_last_error()}")
        print(f"dll={dll}")
        print(f"thread_id={thread_id.value} load_library_exit={exit_code.value} ({exit_code.value:#x})")
        if not exit_code.value:
            # Note: the thread exit code is only the low 32 bits of the
            # HMODULE, so this also (very rarely) fires on a successful
            # load whose handle happens to end in 32 zero bits.
            return fail("Remote LoadLibraryW returned NULL")
        return 0
    finally:
        if thread:
            k.CloseHandle(thread)
        if remote and wait == 0:
            k.VirtualFreeEx(process, remote, 0, 0x8000)
        k.CloseHandle(process)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
