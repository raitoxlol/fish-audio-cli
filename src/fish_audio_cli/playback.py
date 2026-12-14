"""Native playback on this machine or the configured Mac at the other end of SSH."""

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from .api import play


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


def mac_host():
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    config = root / "fish-audio-cli" / "playback.toml"
    if not config.is_file():
        return None
    host = tomllib.loads(config.read_text()).get("mac_host")
    if not isinstance(host, str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9._-]*", host
    ):
        raise ValueError("Set mac_host to an SSH alias in playback.toml.")
    return host


def is_client(host):
    peer = os.environ.get("SSH_CONNECTION", "").split()
    if not peer:
        return False
    # Only auto-route to the configured client, never an arbitrary SSH peer.
    return f"hostname {peer[0]}" in _read("ssh", "-G", host).splitlines()


async def _run(*command, source=None):
    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=source if source else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, errors = await proc.communicate()
        if proc.returncode:
            detail = errors.decode(errors="replace").strip().splitlines()
            raise ValueError(detail[-1][:240] if detail else "Audio playback failed.")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def play_mac(host, path):
    if path.suffix.lower() == ".opus":
        with tempfile.TemporaryDirectory() as directory:
            wav = Path(directory) / "take.wav"
            await _run(
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-i",
                str(path.absolute()),
                str(wav),
            )
            await play_mac(host, wav)
        return
    suffix = path.suffix.lower()
    if suffix not in (".wav", ".mp3"):
        raise ValueError("Choose an MP3, WAV or Opus file.")
    # afplay needs a seekable file. Only the audio travels over the pipe.
    # Never interpolate the local filename or script into the remote command.
    command = f"""
        set -e
        umask 077
        dir=$(mktemp -d)
        clip="$dir/take{suffix}"
        trap 'rm -f "$clip"; rmdir "$dir"' EXIT
        cat > "$clip"
        /usr/bin/afplay "$clip"
    """
    with path.open("rb") as source:
        await _run(
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ClearAllForwardings=yes",
            host,
            command,
            source=source,
        )


class Output:
    def __init__(self):
        self.mode = "auto"

    async def send(self, path, notify):
        host = mac_host() if self.mode != "local" else None
        if host and (self.mode == "mac" or await asyncio.to_thread(is_client, host)):
            notify("▶  Playing on Mac · " + host)
            await play_mac(host, path)
        elif self.mode == "mac":
            raise ValueError("No Mac configured in playback.toml.")
        elif await asyncio.to_thread(local_available):
            notify("▶  Playing on this host")
            await play(path)
        else:
            raise ValueError(
                "No audio output on this host. Use /output mac for the configured Mac."
            )


async def play_once(path):
    await Output().send(path, lambda msg: print(msg, file=sys.stderr, flush=True))
