import argparse
import asyncio
import datetime
import os
import platform
import struct
import sys
from pathlib import Path

# Same WMI workaround as textractor_ws_bridge.py: on some Windows machines
# aiohttp's import calls platform.system() -> platform.uname() -> WMI, which
# hangs before this probe can log or connect.
if sys.platform == "win32":
    _winver = sys.getwindowsversion()
    _machine = os.environ.get("PROCESSOR_ARCHITECTURE") or (
        "AMD64" if struct.calcsize("P") == 8 else "x86"
    )
    platform.win32_ver = lambda *a, **k: (
        str(_winver.major),
        f"{_winver.major}.{_winver.minor}.{_winver.build}",
        "SP0",
        "Multiprocessor Free",
    )
    platform._get_machine_win32 = lambda: _machine

import aiohttp

LOG_MAX_BYTES = 5 * 1024 * 1024


def rotate_log_if_needed(output, max_bytes=LOG_MAX_BYTES):
    """Keep ws_probe.log bounded; the current file becomes ``<name>.1``."""
    try:
        if output.exists() and output.stat().st_size >= max_bytes:
            backup = output.with_name(output.name + ".1")
            backup.unlink(missing_ok=True)
            output.replace(backup)
    except OSError:
        # A reader may hold the file open; keep appending and retry next write.
        pass


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:2333/api/ws/text/origin")
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--output", default=str(Path(__file__).resolve().parent / "ws_probe.log"))
    args = parser.parse_args()
    output = Path(args.output)
    deadline = asyncio.get_running_loop().time() + args.seconds

    def log(message):
        rotate_log_if_needed(output)
        line = f"{datetime.datetime.now().isoformat(timespec='milliseconds')} {message}"
        with output.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
            stream.flush()

    async with aiohttp.ClientSession() as session:
        while asyncio.get_running_loop().time() < deadline:
            try:
                async with session.ws_connect(args.url, heartbeat=20) as ws:
                    log("connected")
                    async for message in ws:
                        if message.type == aiohttp.WSMsgType.TEXT:
                            log("TEXT " + message.data)
                        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.ERROR):
                            break
            except Exception as exc:
                log(f"connection error: {exc!r}")
            if asyncio.get_running_loop().time() < deadline:
                log("disconnected; retrying in 1s")
                await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
