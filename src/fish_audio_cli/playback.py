"""Native playback on this machine or the configured Mac at the other end of SSH."""

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import wave
from functools import lru_cache
from pathlib import Path

from .api import play, player_command


def _read(*args):
    try:
        return subprocess.check_output(
            args, stderr=subprocess.DEVNULL, timeout=2, text=True
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def local_available():
    if not player_command():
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
    def __init__(self, mode="auto"):
        self.mode = mode

    async def route(self) -> str | None:
        """Resolve the paired SSH destination, or None for this machine."""
        host = mac_host() if self.mode != "local" else None
        if host and (self.mode == "mac" or await asyncio.to_thread(is_client, host)):
            return host
        if self.mode == "mac":
            raise ValueError("Set mac_host in playback.toml to pair a Mac.")
        if await asyncio.to_thread(local_available):
            return None
        if host:
            raise ValueError("No audio output here. Try /output mac or --device mac.")
        if not player_command():
            raise ValueError("No audio output. Install mpv, ffplay or afplay.")
        raise ValueError("No audio output. Select a speaker or pair a Mac.")

    async def describe(self):
        host = await self.route()
        if host:
            return f"Paired Mac · {host} · afplay"
        player = player_command()
        return f"This host · {player[0]}" if player else "This host"

    async def send(self, path, notify):
        host = await self.route()
        if host:
            notify("▶  Playing on Mac · " + host)
            await play_mac(host, path)
        else:
            notify("▶  Playing on this host")
            await play(path)

    async def sound_check(self, notify):
        """Play a local chime through the same route as a take. Never call Fish."""
        pcm = await asyncio.to_thread(chime)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sound-check.wav"
            with wave.open(str(path), "wb") as clip:
                clip.setparams((1, 2, CHIME_RATE, 0, "NONE", ""))
                clip.writeframes(pcm)
            await self.send(path, notify)


CHIME_RATE = 44100


@lru_cache(maxsize=1)
def chime():
    """Three soft, overlapping notes with a short attack and a clean fade."""
    import numpy as np

    clock = np.arange(round(1.65 * CHIME_RATE)) / CHIME_RATE
    samples = np.zeros_like(clock)
    for start, frequency in ((0, 440), (0.22, 659.255), (0.45, 880)):
        t = np.maximum(0, clock - start)
        phase = 2 * np.pi * frequency * t
        envelope = np.minimum(t / 0.012, 1) * np.exp(-4 * t)
        samples += envelope * (np.sin(phase) + 0.15 * np.sin(2 * phase))
    samples *= np.minimum(1, (clock[-1] - clock) / 0.12)
    return (samples * 5600).astype("<i2").tobytes()


async def doctor(mode, test):
    output = Output(mode)
    print(
        "Waveforms  "
        + ("FFmpeg" if shutil.which("ffmpeg") else "Install FFmpeg for waveforms"),
        flush=True,
    )
    print("Playback   " + await output.describe(), flush=True)
    if test:
        await output.sound_check(print)
        print("Sound check finished.")
    else:
        print("Add --play to test the output with a short chime.")


async def play_once(path, mode="auto"):
    await Output(mode).send(path, lambda msg: print(msg, file=sys.stderr, flush=True))
