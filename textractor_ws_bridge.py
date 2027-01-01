import argparse
import asyncio
import datetime
import json
import os
import platform
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from origin_policy import origin_allowed, write_origin_allowed

# On some Windows machines the WMI query behind platform.win32_ver() /
# platform._get_machine_win32() hangs forever. aiohttp imports platform.system()
# -> platform.uname() -> WMI while importing, which would stall the bridge before
# it logs or listens. Bypass those two calls before importing aiohttp and derive
# the values from the running Windows version and architecture instead of
# hard-coding one machine's numbers.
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

from aiohttp import web, WSMsgType
from text_filter import ArtemisTextFilter


def forbidden_origin():
    return web.Response(status=403, text="forbidden origin")


class TextractorWsBridge:
    LOG_MAX_BYTES = 5 * 1024 * 1024
    QUEUE_DROP_LOG_INTERVAL = 5.0
    QUEUE_DROP_LOG_BATCH = 500

    def __init__(self, pid, root, seconds):
        self.pid = pid
        self.root = root
        self.seconds = seconds
        self.runtime = root / "Textractor_260801" / "x64"
        self.cli_path = self.runtime / "TextractorCLI.exe"
        self.dll_path = self.runtime / "texthook.dll"
        self.log_path = root / f"textractor_ws_bridge_{pid}.log"
        self.loop = None
        self.lines = asyncio.Queue(maxsize=1000)
        self.clients = set()
        self.process = None
        self.stop_event = asyncio.Event()
        self.last_text = ""
        self.last_code = ""
        self.last_at = ""
        self.messages = 0
        self.text_filter = ArtemisTextFilter()
        self.log_lock = threading.Lock()
        self.queue_dropped_total = 0
        self.queue_dropped_pending = 0
        self.queue_drop_last_log = 0.0

    def _rotate_log_if_needed(self):
        """Keep bridge logs bounded; the current file becomes ``<name>.1``.

        The raw CLI stream contains game text, so an unbounded log is both a
        disk-space and a privacy problem when the folder is zipped and shared.
        """
        try:
            if self.log_path.exists() and self.log_path.stat().st_size >= self.LOG_MAX_BYTES:
                backup = self.log_path.with_name(self.log_path.name + ".1")
                backup.unlink(missing_ok=True)
                self.log_path.replace(backup)
        except OSError:
            # A reader may hold the file open; keep appending and retry on the
            # next write instead of losing the log line.
            pass

    def log(self, message):
        line = f"{datetime.datetime.now().isoformat(timespec='seconds')} {message}"
        with self.log_lock:
            self._rotate_log_if_needed()
            with self.log_path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
                stream.flush()

    def start_cli(self):
        self.process = subprocess.Popen(
            [str(self.cli_path)],
            cwd=str(self.runtime),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-16-le",
            errors="replace",
            bufsize=0,
        )
        threading.Thread(target=self.pump_output, daemon=True).start()

    def flush_queue_drops(self):
        """Write one aggregated line for all queue losses since the last report.

        Also called on shutdown (including the ``main`` error path) so a batch
        that is waiting for the next interval or batch threshold is not lost
        when the bridge exits.
        """
        pending = self.queue_dropped_pending
        if not pending:
            return
        self.log(
            f"QUEUE FULL: dropped {pending} oldest line(s) since last report "
            f"(total dropped={self.queue_dropped_total}, queue size={self.lines.maxsize})"
        )
        self.queue_dropped_pending = 0
        self.queue_drop_last_log = time.monotonic()

    def _enqueue_line(self, line):
        try:
            self.lines.put_nowait(line)
            return
        except asyncio.QueueFull:
            # Drop the oldest line rather than growing without bound or
            # blocking the CLI reader thread. Keep a counter and report losses
            # in batches: during a frame flood, one log line per dropped frame
            # would make the log itself part of the problem.
            try:
                self.lines.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self.lines.put_nowait(line)
            except asyncio.QueueFull:
                pass
            self.queue_dropped_total += 1
            self.queue_dropped_pending += 1
            now = time.monotonic()
            if (
                self.queue_dropped_total == 1
                or self.queue_dropped_pending >= self.QUEUE_DROP_LOG_BATCH
                or now - self.queue_drop_last_log >= self.QUEUE_DROP_LOG_INTERVAL
            ):
                self.flush_queue_drops()

    def pump_output(self):
        try:
            for line in self.process.stdout:
                self.log("CLI " + line.rstrip("\r\n"))
                self.loop.call_soon_threadsafe(self._enqueue_line, line.rstrip("\r\n"))
        except Exception as exc:
            self.log(f"output reader error: {exc!r}")
        finally:
            # TextractorCLI exited (or its stdout closed). Stop the bridge
            # instead of idling with cliRunning=false forever; the launcher
            # can start a fresh bridge. Harmless during normal shutdown.
            rc = self.process.poll() if self.process else None
            self.log(f"CLI output ended (exit={rc}); stopping bridge")
            if self.loop is not None:
                self.loop.call_soon_threadsafe(self.stop_event.set)

    def write_cli(self, text):
        proc = self.process
        if proc is None or proc.poll() is not None or proc.stdin is None:
            self.log(f"CLI not running; dropped command {text.strip()!r}")
            return False
        try:
            proc.stdin.write(text)
            proc.stdin.flush()
            return True
        except (BrokenPipeError, OSError, ValueError) as exc:
            self.log(f"CLI stdin write failed: {exc!r}")
            return False

    async def broadcast(self, text):
        async def send_one(ws):
            try:
                await asyncio.wait_for(ws.send_str(text), timeout=2.0)
            except Exception as exc:
                self.log(f"WS send error: {exc!r}")
                self.clients.discard(ws)
                try:
                    await asyncio.wait_for(ws.close(), timeout=1.0)
                except Exception:
                    pass

        # Send concurrently so one slow/dead client cannot stall the stream.
        await asyncio.gather(
            *(send_one(ws) for ws in list(self.clients) if not ws.closed),
            return_exceptions=True,
        )

    async def process_lines(self):
        while True:
            line = await self.lines.get()
            if ":Console:" in line or not line.startswith("["):
                continue
            split = line.find("] ")
            if split < 0:
                continue
            header = line[1:split]
            raw_text = line[split + 2 :]
            text = self.text_filter.clean(header, raw_text)
            if text is None:
                self.log(f"DROP {header} {raw_text[:160]!r}")
                continue
            code = header.rsplit(":", 1)[-1]
            self.last_text = text
            self.last_code = code
            self.last_at = datetime.datetime.now().isoformat(timespec="seconds")
            self.messages += 1
            self.log(f"TEXT {code} {text}")
            await self.broadcast(text)

    async def ws_origin(self, request):
        if not origin_allowed(request):
            self.log(f"WS rejected origin={request.headers.get('Origin')!r}")
            return forbidden_origin()
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        self.clients.add(ws)
        self.log(f"WS origin connected clients={len(self.clients)}")
        try:
            async for message in ws:
                if message.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR):
                    break
        finally:
            self.clients.discard(ws)
            self.log(f"WS origin disconnected clients={len(self.clients)}")
        return ws

    async def textinput(self, request):
        if not write_origin_allowed(request):
            return forbidden_origin()
        # POST only: a cross-site <img>/GET cannot reach a side-effecting
        # endpoint, and browsers send Origin on POST so the policy above
        # applies. Opaque (null) origins are rejected for writes because a
        # sandboxed cross-site iframe can produce them with a form POST.
        # Accept JSON {"text": "..."} (documented) or a form field.
        text = None
        if request.content_type == "application/json":
            try:
                payload = await request.json()
            except Exception:
                payload = None
            if isinstance(payload, dict) and isinstance(payload.get("text"), str):
                text = payload["text"]
        elif request.can_read_body:
            try:
                form = await request.post()
            except Exception:
                form = None
            if form is not None and isinstance(form.get("text"), str):
                text = form["text"]
        if not text:
            return web.Response(
                status=400,
                text='missing text: POST application/json body {"text": "..."} or form field text',
            )
        self.log(f"API textinput {text}")
        await self.broadcast(text)
        return web.Response(text="ok")

    async def health(self, request):
        if not origin_allowed(request):
            return forbidden_origin()
        return web.Response(
            text=json.dumps(
                {
                    "service": "sakura-no-uta-steam-hook-bridge",
                    "pid": self.pid,
                    "cliRunning": bool(self.process and self.process.poll() is None),
                    "clients": len(self.clients),
                    "messages": self.messages,
                    "knownChoices": len(self.text_filter.known_choices),
                    "warnings": list(self.text_filter.warnings),
                    "queueDropped": self.queue_dropped_total,
                    "lastCode": self.last_code,
                    "lastAt": self.last_at,
                    "lastText": self.last_text,
                },
                ensure_ascii=False,
            ),
            content_type="application/json",
        )

    async def shutdown(self, request):
        if not write_origin_allowed(request):
            return forbidden_origin()
        self.stop_event.set()
        return web.Response(text="stopping")

    async def run(self):
        self.loop = asyncio.get_running_loop()
        # The filter stays usable without the option table, but a missing or
        # malformed table must not disappear silently: repeat its warnings in
        # the bridge log (the launcher and /health surface them too).
        for warning in self.text_filter.warnings:
            self.log(f"WARN {warning}")
        self.log(
            f"known_choices loaded {len(self.text_filter.known_choices)} option group(s)"
        )
        app = web.Application()
        app.router.add_get("/api/ws/text/origin", self.ws_origin)
        app.router.add_post("/api/textinput", self.textinput)
        app.router.add_get("/health", self.health)
        app.router.add_post("/shutdown", self.shutdown)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 2333)
        await site.start()
        self.log(f"WS listening 127.0.0.1:2333 pid={self.pid}")
        line_task = asyncio.create_task(self.process_lines())
        try:
            self.start_cli()
            await asyncio.sleep(0.75)
            if not self.write_cli(f"attach -P{self.pid}\n"):
                raise RuntimeError("TextractorCLI exited before attach; see log")
            self.log("CLI attach command sent")
            await asyncio.sleep(1.0)
            injector = self.root / "inject_textractor.py"
            result = await asyncio.to_thread(
                subprocess.run,
                [sys.executable, str(injector), str(self.pid), str(self.dll_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.log(f"injector exit={result.returncode} stdout={result.stdout.strip()} stderr={result.stderr.strip()}")
            if result.returncode:
                raise RuntimeError("hook injection failed; see log")
            wait = asyncio.create_task(self.stop_event.wait())
            if self.seconds > 0:
                done, pending = await asyncio.wait([wait], timeout=self.seconds)
            else:
                await wait
        finally:
            # Flush pending drop counters before the slower detach/cleanup
            # steps, then once more after cleanup and in main()'s finally so
            # nothing is left unreported on any exit path.
            self.flush_queue_drops()
            line_task.cancel()
            if self.process and self.process.poll() is None:
                if self.write_cli(f"detach -P{self.pid}\n"):
                    self.log("detach command sent")
                    await asyncio.sleep(1.0)
                try:
                    if self.process.stdin:
                        self.process.stdin.close()
                except Exception as exc:
                    self.log(f"detach error: {exc!r}")
                try:
                    await asyncio.to_thread(self.process.wait, 10)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    await asyncio.to_thread(self.process.wait, 5)
            await runner.cleanup()
            self.flush_queue_drops()
            self.log("bridge stopped")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("--seconds", type=int, default=0)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    bridge = TextractorWsBridge(args.pid, root, args.seconds)
    try:
        asyncio.run(bridge.run())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        # The launcher starts this process hidden, so an unhandled traceback
        # would otherwise vanish. Record bind/injection/startup failures in
        # the bridge log, which the launcher prints on timeout.
        bridge.log(f"FATAL {type(exc).__name__}: {exc}")
        raise
    finally:
        # Asyncio.run has joined the loop here; flush anything still pending
        # even when run() failed before reaching its own finally block.
        bridge.flush_queue_drops()


if __name__ == "__main__":
    main()
