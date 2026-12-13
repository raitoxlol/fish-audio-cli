import asyncio
import json
from pathlib import Path

import httpx
import pytest

from fish_audio_cli.api import Fish
from fish_audio_cli.studio import Studio

pytestmark = pytest.mark.asyncio


async def test_workflow(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path == "/model":
            return httpx.Response(
                200, json={"items": [{"_id": "abc", "title": "River"}]}
            )
        return httpx.Response(200, content=b"ID3audio")

    app = Studio(Fish("", httpx.MockTransport(handle)))
    async with app.run_test() as pilot:

        async def send(value):
            app.fill(value)
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert app.job is None

        await send("/login")
        assert app.prompt.password
        await send("sample")
        assert "sample" not in app.history and not app.prompt.password
        await send("/speed 1.25")
        await send("/voices --mine")
        assert app.prompt.value == "/voice "
        await pilot.press("enter")
        await pilot.pause()
        assert app.label == "River"
        await send("こんにちは")
        assert len(requests) == 2
        assert requests[0].url.params["self"] == "true"
        assert requests[1].headers["model"] == "s3-pro-free"
        assert requests[1].headers["Authorization"] == "Bearer sample"
        assert json.loads(requests[1].content) == {
            "text": "こんにちは",
            "reference_id": "abc",
            "format": "mp3",
            "prosody": {"speed": 1.25},
        }
        assert next(Path("takes").glob("*.mp3")).read_bytes() == b"ID3audio"
        await pilot.press("up")
        assert app.prompt.value == "こんにちは"
        await send("/format")
        await pilot.press("down", "enter")
        await pilot.pause()
        assert app.fmt == "wav"


@pytest.mark.parametrize("code,data", [(401, b"error"), (402, b"error"), (200, b"")])
async def test_failure(tmp_path, code, data):
    api = Fish(
        "sample", httpx.MockTransport(lambda req: httpx.Response(code, content=data))
    )
    with pytest.raises(ValueError):
        await api.speak("hello", None, "s3-pro-free", 1, tmp_path / "test.wav")
    assert not list(tmp_path.iterdir())


async def test_cancel(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    started = asyncio.Event()

    async def wait(request):
        started.set()
        await asyncio.sleep(60)

    app = Studio(Fish("sample", httpx.MockTransport(wait)))
    async with app.run_test() as pilot:
        await pilot.press("a", "enter")
        await asyncio.wait_for(started.wait(), 2)
        await pilot.press("escape")
        await pilot.pause()
        assert app.job is None
        assert not list(Path("takes").iterdir())


async def test_asr_and_no_overwrite(tmp_path):
    audio = tmp_path / "test.wav"
    audio.write_bytes(b"example")

    def handle(request):
        assert request.url.path == "/v1/asr"
        assert b'name="audio"' in request.content and b"example" in request.content
        return httpx.Response(200, json={"text": "hi"})

    api = Fish("sample", httpx.MockTransport(handle))
    assert await api.transcribe(audio) == "hi"
    with pytest.raises(FileExistsError):
        await api.speak("test", None, "s3-pro", 1, audio)
    assert audio.read_bytes() == b"example"
