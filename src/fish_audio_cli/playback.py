"""Choose a real local sink or play the current take on a paired device."""

import asyncio
import ipaddress
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from aiohttp import web

from .api import play

TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".opus": "audio/ogg"}


def _read(*args):
    try:
        return subprocess.check_output(
            args, stderr=subprocess.DEVNULL, timeout=2, text=True
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def local_available():
    if not any(shutil.which(name) for name in ("mpv", "ffplay", "afplay")):
        return False
    return _read("pactl", "get-default-sink") not in {"auto_null", "dummy"}


def listener_address():
    # Never bind to the public or LAN interfaces. Without Tailscale use a
    # loopback socket that can also be reached with SSH local forwarding.
    for host in _read("tailscale", "ip", "-4").splitlines():
        try:
            if ipaddress.ip_address(host) in ipaddress.ip_network("100.64.0.0/10"):
                return host
        except ValueError:
            continue
    return "127.0.0.1"


class Listener:
    """A session-scoped URL exposing exactly one selected audio buffer."""

    def __init__(self):
        self.url = ""
        self.runner = None
        self.content = b""
        self.revision = 0
        self.ended = asyncio.Event()
        self.opened = asyncio.Event()

    async def start(self, host):
        prefix = "/" + secrets.token_urlsafe(18) + "/"
        app = web.Application()
        app.router.add_get(prefix, self.page)
        app.router.add_get(prefix + "current", self.current)
        app.router.add_get(prefix + "take/{revision}", self.audio)
        app.router.add_post(prefix + "ended/{revision}", self.finish)
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await self.runner.setup()
        try:
            await web.TCPSite(self.runner, host, 0).start()
        except BaseException:
            await self.close()
            raise
        self.url = f"http://{host}:{self.runner.addresses[0][1]}{prefix}"

    async def close(self):
        if self.runner:
            await self.runner.cleanup()
        self.runner = None
        self.url = ""
        self.content = b""

    def select(self, path):
        media_type = TYPES.get(path.suffix.lower())
        if not media_type:
            raise ValueError("Choose an MP3, WAV or Opus file.")
        content = path.read_bytes()
        if not content:
            raise ValueError("Empty take.")
        self.content = content
        self.media_type = media_type
        self.revision += 1
        self.ended.clear()
        self.opened.clear()

    async def page(self, _request):
        return web.Response(
            text=Path(__file__).with_name("listen.html").read_text(),
            content_type="text/html",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    async def current(self, _request):
        return web.json_response(self.revision, headers={"Cache-Control": "no-store"})

    def check(self, request):
        if not self.content or request.match_info["revision"] != str(self.revision):
            raise web.HTTPNotFound()

    async def audio(self, request):
        self.check(request)
        self.opened.set()
        # Mobile audio players often probe with a short byte range first.
        body = self.content
        headers = {"Cache-Control": "no-store", "Accept-Ranges": "bytes"}
        status = 200
        if "Range" in request.headers:
            try:
                start, end, _ = request.http_range.indices(len(body))
            except ValueError:
                raise web.HTTPRequestRangeNotSatisfiable() from None
            if end <= start:
                raise web.HTTPRequestRangeNotSatisfiable()
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{len(body)}"
            body = body[start:end]
            status = 206
        return web.Response(
            body=body, content_type=self.media_type, status=status, headers=headers
        )

    async def finish(self, request):
        self.check(request)
        self.ended.set()
        return web.Response(status=204)


class Output:
    def __init__(self):
        self.listener = Listener()
        self.mode = "auto"

    async def send(self, path, notify):
        if self.mode == "local" or (
            self.mode == "auto"
            and not self.listener.url
            and await asyncio.to_thread(local_available)
        ):
            notify("▶  Playing on this host")
            try:
                await play(path)
                return
            except (OSError, ValueError) as error:
                if self.mode == "local":
                    raise
                notify(f"{error} · Trying browser playback.")
        first = not self.listener.url
        if first:
            host = await asyncio.to_thread(listener_address)
            await self.listener.start(host)
        self.listener.select(path)
        if first:
            notify(
                "Open this link and press Play once. Leave the tab open for autoplay."
            )
            if host == "127.0.0.1":
                notify("Loopback only · Use SSH port forwarding for remote playback.")
        else:
            notify("▶  Sent to browser · Reopen if disconnected")
        notify(self.listener.url)

    async def close(self):
        await self.listener.close()


async def play_once(path):
    output = Output()
    try:
        await output.send(path, lambda msg: print(msg, file=sys.stderr, flush=True))
        listener = output.listener
        if listener.url:
            try:
                await asyncio.wait_for(listener.opened.wait(), 120)
                await asyncio.wait_for(listener.ended.wait(), 3600)
            except TimeoutError:
                raise ValueError(
                    f"Listening link expired. Audio saved at {path}"
                ) from None
    finally:
        await output.close()
