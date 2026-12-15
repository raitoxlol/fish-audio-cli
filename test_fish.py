import asyncio
import json
import sys
import tomllib
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest

from fish_audio_cli import auth, main, playback
from fish_audio_cli.api import Fish
from fish_audio_cli.library import Editor
from fish_audio_cli.ocean import render
from fish_audio_cli.preferences import Voice
from fish_audio_cli.scene import Cinema, WhaleView
from fish_audio_cli.studio import Studio

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def keyring(monkeypatch):
    # Never access the developer's real desktop or key in tests.
    store = {}

    def fake(command, *args, value=""):
        if command == "store":
            store["key"] = value
        elif command == "clear":
            store.clear()
        else:
            assert command == "lookup"
            return store.get("key", "")

    monkeypatch.delenv("FISH_API_KEY", raising=False)
    monkeypatch.setattr(playback, "mac_host", lambda: None)
    monkeypatch.setattr(auth, "_keyring", fake)
    return store


async def test_version_matches_package_without_accessing_keyring(monkeypatch, capsys):
    project = tomllib.loads(Path(__file__).with_name("pyproject.toml").read_text())
    monkeypatch.setattr(sys, "argv", ["fish-audio", "--version"])
    monkeypatch.setattr("fish_audio_cli.load_key", lambda: pytest.fail("key lookup"))
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 0
    assert (
        capsys.readouterr().out.strip() == f"fish-audio {project['project']['version']}"
    )


async def test_workflow(tmp_path, monkeypatch, keyring):
    monkeypatch.chdir(tmp_path)
    requests = []
    played = []

    async def local_play(path):
        played.append(path)

    monkeypatch.setattr(playback, "local_available", lambda: True)
    monkeypatch.setattr(playback, "play", local_play)

    def handle(request):
        if request.url.path == "/apikey/self":
            assert request.method == "GET"
            return httpx.Response(200, json={"_id": "example"})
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
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert app.job is None

        await send("/login")
        assert app.prompt.password
        await send("sample")
        assert "sample" not in app.history and not app.prompt.password
        assert keyring == {"key": "sample"}
        assert auth.load_key() == "sample"
        await send("/speed 1.25")
        await send("/voices --mine")
        assert app.prompt.value == "/voice "
        await pilot.press("enter")
        await pilot.pause()
        assert app.label == "River"
        assert Voice.load() == Voice("abc", "River")
        restarted = Studio(Fish(""))
        assert (restarted.voice, restarted.label) == ("abc", "River")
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
        assert played == list(Path("takes").glob("*.mp3"))
        await send("/autoplay off")
        await send("save only")
        assert len(played) == 1
        await pilot.press("ctrl+p")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(played) == 2 and played[-1].suffix == ".wav"
        await send("/logout")
        assert not keyring and not app.api.key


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


@pytest.mark.parametrize("code", [401, 403, 500])
async def test_failed_login_preserves_previous_key(keyring, code):
    keyring["key"] = "previous"
    api = Fish(
        auth.load_key(),
        httpx.MockTransport(lambda request: httpx.Response(code, text="invalid")),
    )
    with pytest.raises(ValueError) as error:
        await auth.login(api, "invalid")
    assert "invalid" not in str(error.value)
    assert auth.load_key() == api.key == "previous"


async def test_session_only_when_keyring_unavailable(monkeypatch):
    def missing(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(auth, "_keyring", missing)
    assert not auth.load_key()
    api = Fish(
        "",
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"_id": "example"})
        ),
    )
    result = await auth.login(api, "sample", session_fallback=True)
    assert "session only" in result and api.key == "sample"
    assert "session" in auth.logout(api) and not api.key
    monkeypatch.setenv("FISH_API_KEY", "override")
    assert auth.load_key() == "override"


async def test_login_privacy(keyring):
    app = Studio(Fish(""))
    async with app.run_test() as pilot:
        app.fill("/login")
        await pilot.press("enter")
        await pilot.pause()
        app.fill("private-value")
        await pilot.pause()
        assert app.prompt.password and not app.options
        assert "private-value" not in app.export_screenshot()
        await pilot.press("escape", "up")
        assert not app.prompt.value and not app.prompt.password and not app.history
        app.fill("/login private-value")
        await pilot.press("enter")
        await pilot.pause()
        assert not app.history and not keyring
        assert "private-value" not in app.export_screenshot()


async def test_layout_and_palette():
    app = Studio(Fish("sample"))
    async with app.run_test(size=(100, 30)) as pilot:
        for width, height in [(80, 24), (64, 23), (48, 16), (32, 10), (100, 30)]:
            await pilot.resize_terminal(width, height)
            await pilot.pause()
            for node in [
                app.prompt,
                app.query_one("#keys"),
                app.query_one("#settings"),
                app.query_one("#logo"),
            ]:
                assert node.region.bottom <= height and node.region.right <= width
                assert node.region.height > 0 and node.region.y >= 0
            await pilot.press("/", "up")
            assert app.options[app.selected][0] == "/quit"
            assert app.query_one("#palette").region.bottom <= app.prompt.region.y
            assert app.query_one("#keys").region.bottom <= height
            await pilot.press("escape")
        app.fill("/speed 1.2")
        await pilot.press("enter")
        await pilot.pause()
        assert app.query_one("#mast").display and not app.query_one("#logo").display
        app.fill("/clear")
        await pilot.press("enter")
        await pilot.pause()
        assert app.query_one("#logo").display and not app.query_one("#mast").display
        assert app.rate == 1.2


async def test_camera_keeps_draft_and_restores_layout():
    app = Studio(Fish(""))
    async with app.run_test(size=(90, 29)) as pilot:
        app.fill("a line in progress")
        await pilot.pause()
        home = app.query_one("#logo", WhaleView)
        assert home.elapsed > 0
        await pilot.press("f2", "space")
        assert isinstance(app.screen, Cinema)
        view = app.screen.query_one(WhaleView)
        assert view.paused
        t = view.elapsed
        await pilot.press("right", "up")
        assert view.yaw_offset > 0 and view.tilt > 0 and t == view.elapsed
        await pilot.resize_terminal(45, 16)
        await pilot.pause()
        assert len(view.lines) == 16
        await pilot.press("escape")
        await pilot.pause()
        assert app.prompt.has_focus and app.prompt.value == "a line in progress"
        assert app.compact and home.paused
        assert home.yaw_offset == view.yaw_offset and home.tilt == view.tilt
        await pilot.press("f3")
        assert not home.paused
        app.fill("/whale")
        await pilot.press("enter")
        assert isinstance(app.screen, Cinema)
        await pilot.press("f2")
        assert not isinstance(app.screen, Cinema)


async def test_three_dimensional_orbit():
    front = render(80, 32, 0, 0)
    assert not np.array_equal(front, render(80, 32, 1, 0))
    assert not np.array_equal(front, render(80, 32, 0, np.pi / 2))
    for i, yaw in enumerate(np.linspace(0, 2 * np.pi, 18)):
        image = render(96, 42, i * 0.46, float(yaw), 0.45 * np.sin(yaw))
        assert image.shape == (42, 96, 3)
        water = np.all(image == [11, 17, 32], axis=2)
        assert water[0].all() and water[-1].all()
        assert water[:, 0].all() and water[:, -1].all()
        # The planar mark turns edge-on, collapsing the 14 columns into one.
        assert (~water).sum() > 220 * abs(np.cos(yaw))
        assert (~water).any(axis=1).sum() > 10


async def test_logo_silhouette():
    image = render(156, 68, 0, 0, 0)
    mask = np.any(image != [11, 17, 32], axis=2)
    starts = np.flatnonzero(np.diff(mask.any(axis=0).astype(int), prepend=0) == 1)
    assert len(starts) == 14
    # The fourth bar splits at the tail. Six more split along the underside.
    splits = [
        np.count_nonzero(np.diff(mask[:, x + 2].astype(int), prepend=0) == 1)
        for x in starts
    ]
    assert splits == [1, 1, 1, 2, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2]


async def test_dummy_output_fails_instead_of_silence(tmp_path, monkeypatch):
    monkeypatch.setattr(playback.shutil, "which", lambda name: name)
    monkeypatch.setattr(playback, "_read", lambda *args: "auto_null")
    with pytest.raises(ValueError, match="No audio output"):
        await playback.Output().send(tmp_path / "take.mp3", lambda msg: None)


async def test_ssh_audio_goes_only_to_configured_mac(tmp_path, monkeypatch):
    monkeypatch.setattr(playback, "mac_host", lambda: "my-mac")
    monkeypatch.setattr(playback, "_read", lambda *args: "hostname 192.0.2.1")
    monkeypatch.setattr(playback, "local_available", lambda: False)
    path = tmp_path / "this take.mp3"
    path.write_bytes(b"sample audio")
    calls = []

    async def fake_run(*args, source):
        assert args[0] == "ssh" and args[-2] == "my-mac"
        assert "afplay" in args[-1] and str(path) not in args[-1]
        calls.append(source.read())

    monkeypatch.setattr(playback, "_run", fake_run)
    output = playback.Output()
    monkeypatch.setenv("SSH_CONNECTION", "192.0.2.1 10000 192.0.2.2 22")
    await output.send(path, lambda msg: None)
    assert calls == [b"sample audio"]
    monkeypatch.setenv("SSH_CONNECTION", "192.0.2.3 10000 192.0.2.2 22")
    with pytest.raises(ValueError, match="No audio output"):
        await output.send(path, lambda msg: None)
    assert len(calls) == 1
    output.mode = "mac"
    await output.send(path, lambda msg: None)
    assert len(calls) == 2


@pytest.mark.parametrize(
    "option,expected", [([], True), (["--no-play"], False), (["--play"], True)]
)
async def test_shell_autoplay(monkeypatch, tmp_path, option, expected):
    calls = []
    path = tmp_path / "clip.mp3"

    async def speak(*args):
        return path

    async def played(file, mode):
        calls.append((file, mode))

    monkeypatch.setattr(Fish, "speak", speak)
    monkeypatch.setattr(playback, "play_once", played)
    monkeypatch.setattr(sys, "argv", ["fish-audio", "say", "hello", *option])
    await asyncio.to_thread(main)
    assert calls == ([(path, "auto")] if expected else [])


async def test_first_take_survives_cancel_and_bad_key(keyring, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = []
    draft = "  A new horizon.  "

    def handle(request):
        calls.append(request.url.path)
        assert request.url.path == "/apikey/self"
        if len(calls) == 1:
            return httpx.Response(401)
        return httpx.Response(200, json={"_id": "test"})

    app = Studio(Fish("", httpx.MockTransport(handle)))
    async with app.run_test() as pilot:
        await pilot.press("enter")
        assert app.prompt.password and not calls
        await pilot.press("escape")
        app.fill(draft)
        await pilot.press("enter")
        assert app.prompt.password and not app.prompt.value
        assert not app.history and not calls
        app.fill("private-value")
        await pilot.press("f1", "ctrl+g", "escape")
        assert app.prompt.value == draft and not app.prompt.password
        assert not calls and not keyring
        for key in ("invalid", "accepted"):
            await pilot.press("enter")
            assert app.prompt.password
            app.fill(key)
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert not app.prompt.password and app.prompt.value == draft
            assert not app.history and not app.session and not app.script
            assert key not in app.export_screenshot()
        assert keyring == {"key": "accepted"} and app.api.key == "accepted"
        assert len(calls) == 2


async def test_editor_draft_waits_for_explicit_generation_after_sign_in(
    keyring, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    text = "Listen.\nThere's a whale singing."

    def handle(request):
        assert request.url.path == "/apikey/self"
        return httpx.Response(200, json={"_id": "test"})

    app = Studio(Fish("", httpx.MockTransport(handle)))
    async with app.run_test() as pilot:
        app.fill("Original line")
        await pilot.press("ctrl+g")
        app.screen.editor.load_text(text)
        await pilot.press("ctrl+s", "escape")
        assert isinstance(app.screen, Editor) and app.screen.editor.text == text
        await pilot.press("ctrl+s")
        assert app.prompt.password
        app.fill("sample")
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, Editor)
        assert app.screen.editor.text == text and not app.script
        await pilot.press("escape")
        assert app.prompt.value == "Original line" and keyring == {"key": "sample"}


async def test_doctor_chime_is_offline_and_uses_the_same_output_as_play(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fish_audio_cli.load_key", lambda: pytest.fail("key lookup"))
    monkeypatch.setattr(playback, "mac_host", lambda: "paired")
    monkeypatch.setattr(playback, "local_available", lambda: False)
    sent = []

    async def send(host, path):
        assert host == "paired"
        if not sent:
            with wave.open(str(path), "rb") as wav:
                assert wav.getparams()[:3] == (1, 2, playback.CHIME_RATE)
                data = wav.readframes(wav.getnframes())
                assert data == playback.chime()
                samples = np.frombuffer(data, "<i2")
                assert samples[0] == samples[-1] == 0
                assert 4000 < np.abs(samples).max() < 16000
        sent.append(path)

    monkeypatch.setattr(playback, "play_mac", send)
    for args in (["doctor"], ["doctor", "--play"], ["play", "last.wav"]):
        monkeypatch.setattr(sys, "argv", ["fish-audio", *args, "--device", "mac"])
        await asyncio.to_thread(main)
        if len(args) == 1:
            assert not sent
    assert len(sent) == 2 and not sent[0].exists()
    assert sent[1] == Path("last.wav") and not Path("takes").exists()
    assert "Sound check finished" in capsys.readouterr().out


async def test_doctor_reports_unavailable_output_without_playing(monkeypatch, capsys):
    monkeypatch.setattr(playback, "local_available", lambda: False)
    monkeypatch.setattr(playback, "player_command", lambda: None)
    monkeypatch.setattr(sys, "argv", ["fish-audio", "doctor", "--play"])
    with pytest.raises(SystemExit) as result:
        await asyncio.to_thread(main)
    assert result.value.code == 1
    assert "Install mpv" in capsys.readouterr().err
