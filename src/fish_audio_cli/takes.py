"""Audio files live in ./takes. Scripts and decoded envelopes stay in memory."""

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from .api import FORMATS
from .models import MODELS

SAMPLE_RATE = 8000
WINDOW = 80  # 10 ms


@dataclass(frozen=True)
class Waveform:
    seconds: float
    peaks: np.ndarray

    def columns(self, width: int) -> np.ndarray:
        """Preserve brief syllables while fitting a terminal of any width."""
        positions = np.arange(width) * len(self.peaks) // width
        return np.maximum.reduceat(self.peaks, positions)


@dataclass
class Take:
    path: Path
    text: str = ""
    model: str = ""
    voice: str = ""
    rate: float = 1.0
    waveform: Waveform | None = None
    recorded: datetime | None = None

    @property
    def title(self):
        if self.recorded and not self.text:
            return self.recorded.strftime("%Y-%m-%d   %H:%M:%S")
        return " ".join(self.text.split()) or self.path.name

    @property
    def format(self):
        return self.path.suffix[1:].upper()

    async def analyze(self):
        if self.waveform is None:
            self.waveform = await decode(self.path)


def saved_take(path: Path) -> Take:
    """Recover only the time and model encoded in a CLI-generated file name."""
    match = re.fullmatch(r"take-(\d{8}-\d{6}-\d{6})-(.+)", path.stem)
    if not match or match[2] not in MODELS:
        return Take(path)
    try:
        recorded = datetime.strptime(match[1], "%Y%m%d-%H%M%S-%f")
    except ValueError:
        return Take(path)
    return Take(path, model=match[2], recorded=recorded)


def recordings(session: dict[Path, Take]) -> list[Take]:
    files = sorted(
        (
            path
            for path in Path("takes").glob("take-*")
            if path.suffix[1:].lower() in FORMATS and path.is_file()
        ),
        reverse=True,
    )
    return [session.get(path) or saved_take(path) for path in files]


async def decode(path: Path) -> Waveform | None:
    """Read mono PCM in small chunks. Analysis is optional, even for playback."""
    try:
        process = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path.absolute()),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "s16le",
            "-",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return None
    frames = 0
    chunks = []
    try:
        async with asyncio.timeout(5):
            while True:
                try:
                    data = await process.stdout.readexactly(WINDOW * 2 * 100)
                except asyncio.IncompleteReadError as exc:
                    data = exc.partial
                if data:
                    samples = np.frombuffer(data, dtype="<i2").astype(np.float32)
                    frames += len(samples)
                    chunks.append(
                        np.maximum.reduceat(
                            abs(samples), np.arange(0, len(samples), WINDOW)
                        )
                    )
                if len(data) < WINDOW * 2 * 100:
                    break
            if await process.wait() or not frames:
                return None
    except (TimeoutError, OSError, ValueError):
        return None
    finally:
        if process.returncode is None:
            process.kill()
            await process.communicate()
    peaks = np.concatenate(chunks)
    # Compress the dynamic range to keep soft speech legible in three rows.
    return Waveform(frames / SAMPLE_RATE, np.sqrt(peaks / max(1, peaks.max())))
