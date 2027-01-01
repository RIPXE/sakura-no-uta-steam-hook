import argparse
import asyncio
import datetime
from pathlib import Path

import aiohttp


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:2333/api/ws/text/origin")
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--output", default=str(Path(__file__).resolve().parent / "ws_probe.log"))
    args = parser.parse_args()
    output = Path(args.output)
    deadline = asyncio.get_running_loop().time() + args.seconds

    def log(message):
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


asyncio.run(main())

