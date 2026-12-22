import ctypes
import os
import sys
import threading
import time

import uvicorn

from ultron.server import create_app


def wait_for_exit(pid: int) -> None:
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if handle:
            kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
        return
    while True:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(2)


def stop_with_parent(pid: int) -> None:
    wait_for_exit(pid)
    os._exit(0)


if __name__ == "__main__":
    parent = os.environ.get("ULTRON_PARENT", "")
    if parent.isdigit():
        threading.Thread(target=stop_with_parent, args=(int(parent),), daemon=True).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ.get("ULTRON_PORT", "8765")), log_level="warning")
