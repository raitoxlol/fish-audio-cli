import asyncio
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import httpx

from .preferences import Voice

MODELS = (
    "s3-pro-free",
    "s3-pro",
    "drama-3",
    "s2.1-pro-free",
    "s2.1-pro",
    "s2-pro",
    "s1",
)
FORMATS = ("mp3", "wav", "opus")


def model_id(value: str) -> str:
    """Resolve friendly names without sending an unknown ID to the API."""
    name = "-".join(value.lower().split())
    return {"s3": "s3-pro-free", "s3-free": "s3-pro-free"}.get(name, name)


def speed(value):
    number = float(value)
    if not 0.5 <= number <= 2:
        raise ValueError("Speed must be between 0.5 and 2.")
    return number


def destination(fmt):
    return Path("takes") / datetime.now().strftime(f"take-%Y%m%d-%H%M%S-%f.{fmt}")


class Fish:
    def __init__(self, key, transport=None):
        self.key = key
        self.transport = transport

    def client(self):
        if not self.key:
            raise ValueError("Use /login or set FISH_API_KEY first.")
        return httpx.AsyncClient(
            base_url="https://api.fish.audio",
            headers={"Authorization": f"Bearer {self.key}"},
            timeout=120,
            transport=self.transport,
        )

    async def check(self, response):
        if response.is_success:
            return
        await response.aread()
        hints = {
            401: "Check your API key with /login.",
            402: "API credit required. For speech, try s3-pro-free.",
            429: "Rate limit reached. Try again later.",
        }
        message = hints.get(response.status_code)
        if not message:
            try:
                message = response.json().get("message")
            except (ValueError, AttributeError):
                pass
        raise ValueError(
            f"Fish Audio · {response.status_code} · {str(message or response.reason_phrase)[:300].replace(self.key, '***')}"
        )

    async def verify(self):
        async with self.client() as client:
            response = await client.get("/apikey/self", timeout=15)
            if response.status_code in (401, 403):
                raise ValueError(
                    "Fish Audio rejected this key. Check fish.audio/app/api-keys."
                )
            if response.status_code != 200:
                raise ValueError(
                    f"Could not verify the key · HTTP {response.status_code}"
                )
            if not response.json().get("_id"):
                raise ValueError("Unexpected reply while checking the key.")

    async def voices(self, query):
        params = {"page_size": 8}
        if query == "--mine":
            params["self"] = "true"
        elif query:
            params["title"] = query
        async with self.client() as client:
            response = await client.get("/model", params=params)
            await self.check(response)
            return [(v["_id"], v["title"]) for v in response.json()["items"]]

    async def transcribe(self, path):
        async with self.client() as client:
            with path.open("rb") as audio:
                response = await client.post(
                    "/v1/asr", files={"audio": (path.name, audio)}
                )
            await self.check(response)
            return response.json()["text"]

    async def speak(self, text, voice, model, rate, path):
        fmt = path.suffix[1:].lower()
        if fmt not in FORMATS or model not in MODELS or not text.strip():
            raise ValueError("Check text, model and output extension (mp3, wav, opus).")
        if path.exists():
            raise FileExistsError(f"Already exists · {path}")
        body = {
            "text": text,
            "format": fmt,
            "prosody": {"speed": speed(rate)},
            "reference_id": voice or Voice.load().id,
        }
        async with self.client() as client:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                part = Path(output.name)
                try:
                    async with client.stream(
                        "POST", "/v1/tts", headers={"model": model}, json=body
                    ) as response:
                        await self.check(response)
                        if "json" in response.headers.get(
                            "content-type", ""
                        ) or response.headers.get("content-type", "").startswith(
                            "text/"
                        ):
                            raise ValueError("Expected audio from Fish Audio.")
                        async for chunk in response.aiter_bytes():
                            output.write(chunk)
                    if not output.tell():
                        raise ValueError("Fish Audio returned empty audio.")
                    output.flush()
                    os.link(part, path)
                except httpx.TimeoutException as exc:
                    raise ValueError(
                        f"Fish Audio timed out on {model}. No take was saved."
                    ) from exc
                finally:
                    part.unlink(missing_ok=True)
        return path


async def play(path):
    for command in (
        ["mpv", "--no-video", "--no-terminal"],
        ["ffplay", "-nodisp", "-autoexit"],
        ["afplay"],
    ):
        if shutil.which(command[0]):
            proc = await asyncio.create_subprocess_exec(
                *command, str(path.absolute()), stdout=-3, stderr=-3
            )
            try:
                if await proc.wait():
                    raise ValueError(f"Playback failed · {path}")
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            return
    raise ValueError("Install mpv or ffplay for playback.")
