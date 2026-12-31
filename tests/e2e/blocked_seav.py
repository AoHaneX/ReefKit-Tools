"""Runs `python -m seav ARGS` inside a Windows Job that forbids creating desktops, as the sandboxes of automation tools
do: the print engine of SeaV then reports itself unavailable instead of aborting. The test double of a PC where the PDF
cannot be made. Usage: `python blocked_seav.py --api REQUEST RESPONSE`; the exit code is the child's."""

import ctypes
import subprocess
import sys
from ctypes import wintypes

JOB_LIMIT_UILIMIT, JOB_CLASS_UI_RESTRICTIONS, JOB_DESKTOP = 4, 4, 0x40


def main() -> int:
    kernel, ntdll = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job, limit = kernel.CreateJobObjectW(None, None), wintypes.DWORD(JOB_DESKTOP)
    assert kernel.SetInformationJobObject(job, JOB_CLASS_UI_RESTRICTIONS, ctypes.byref(limit), ctypes.sizeof(limit))
    child = subprocess.Popen(  # noqa: S603 - the interpreter running this file, a fixed module and the given arguments
        [sys.executable, "-m", "seav", *sys.argv[1:]],
        creationflags=0x4,  # suspended until it is inside the job
    )
    assert kernel.AssignProcessToJobObject(job, int(child._handle)), "job refused"  # noqa: SLF001
    ntdll.NtResumeProcess(wintypes.HANDLE(int(child._handle)))  # noqa: SLF001
    code = child.wait()
    kernel.CloseHandle(job)
    return code


if __name__ == "__main__":
    sys.exit(main())
