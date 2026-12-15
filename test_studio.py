"""Studio acceptance tests use offline HTTP fixtures and never play real sound."""

import asyncio
import io
import json
import shutil
import sys
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest
from textual import events

from fish_audio_cli import main, playback, takes
from fish_audio_cli.api import Fish
from fish_audio_cli.appearance import Appearance
from fish_audio_cli.guide import Guide
from fish_audio_cli.library import Editor, Library
from fish_audio_cli.player import TakeCard, timestamp, waveform
from fish_audio_cli.preferences import (
    DEFAULT_LOOK,
    PALETTES,
    Voice,
    WhaleStyle,
    config_dir,
)
from fish_audio_cli.scene import WhaleView
from fish_audio_cli.studio import Studio
from fish_audio_cli.takes import Waveform, decode, recordings


def tone():
    """A 250 ms burst, 250 ms of silence, then 500 ms of softer sound."""
    samples = np.sin(np.arange(8000) * np.pi / 10) * 24000
    samples[2000:4000] = 0
    samples[4000:] *= 0.25
    output = io.BytesIO()
    with wave.open(output, "wb") as clip:
        clip.setparams((1, 2, 8000, 0, "NONE", ""))
        clip.writeframes(samples.astype("<i2").tobytes())
    return output.getvalue()


@pytest.fixture
def studio(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    requests, played = [], []

    async def fake_play(path, notify):
        notify("Playing")
        played.append(path)

    def handle(request):
        assert request.url.path == "/v1/tts"
        requests.append((request.headers["model"], json.loads(request.content)["text"]))
        return httpx.Response(200, content=tone())

    app = Studio(Fish("sample", httpx.MockTransport(handle)))
    app.fmt = "wav"
    monkeypatch.setattr(app.output, "send", fake_play)
    return app, requests, played


async def submit(pilot, line):
    pilot.app.fill(line)
    await pilot.pause()
    await pilot.press("enter")
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()
    assert pilot.app.job is None


def displayed_text(widget):
    return "\n".join(widget.render_line(y).text for y in range(widget.size.height))


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminal output")
@pytest.mark.parametrize("tty", [True, False])
def test_startup_sync_ends_on_first_frame_or_failed_launch(studio, monkeypatch, tty):
    app, _, _ = studio
    output = io.StringIO()
    monkeypatch.setattr(output, "isatty", lambda: tty)
    monkeypatch.setattr(sys, "stderr", output)
    start = "\033[?2026h" if tty else ""
    complete = start + ("\033[?2026l" if tty else "")

    def ready():
        assert output.getvalue() == start
        app.on_ready()
        assert output.getvalue() == complete

    monkeypatch.setattr(app, "run", ready)
    app.launch()
    assert output.getvalue() == complete

    def failed():
        raise RuntimeError("startup failure")

    monkeypatch.setattr(app, "run", failed)
    with pytest.raises(RuntimeError, match="startup failure"):
        app.launch()
    assert output.getvalue() == complete * 2


@pytest.mark.asyncio
async def test_engine_shortcuts_and_repeat(studio):
    app, requests, played = studio
    async with app.run_test() as pilot:
        app.fill("Hear the sea.")
        await pilot.press("ctrl+o", "down", "escape")
        assert app.model == "s3-pro-free"
        assert app.prompt.value == "Hear the sea."
        await pilot.press("ctrl+o", "down", "enter")
        await pilot.pause()
        assert app.model == "s3-pro"
        assert app.prompt.value == "Hear the sea."
        await submit(pilot, app.prompt.value)
        await submit(pilot, "/model drama 3")
        await submit(pilot, "/again")
        await submit(pilot, "/model s3")
        await submit(pilot, "/again")
        assert requests == [
            (m, "Hear the sea.") for m in ("s3-pro", "drama-3", "s3-pro-free")
        ]
        assert len(played) == 3
        assert len(app.session) == 3
        assert app.session[played[0]].model == "s3-pro"
        assert app.session[played[-1]].model == "s3-pro-free"
        assert all(p.is_file() for p in played)
        # No transcript or credentials alongside saved audio.
        assert set(Path("takes").iterdir()) == set(played)


@pytest.mark.asyncio
async def test_compare_by_recency_and_library(studio):
    app, requests, played = studio
    async with app.run_test(size=(92, 28)) as pilot:
        await submit(pilot, "Older")
        await submit(pilot, "Latest")
        first, second = played
        await submit(pilot, "/compare")
        assert played[-2:] == [first, second]
        await submit(pilot, "/compare 1 9")
        assert len(played) == 4
        app.fill("Keep my draft.")
        await pilot.press("ctrl+t")
        assert isinstance(app.screen, Library)
        assert app.screen.takes[0].path == second
        await pilot.press("space")
        assert app.screen.pin == 0 and app.screen.index == 1
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert played[-2:] == [second, first]
        assert len(requests) == 2
        assert app.prompt.value == "Keep my draft."
        assert [c.badge for c in app.query(TakeCard)][-2:] == ["A", "B"]
        last = app.query(TakeCard).last()
        feed = app.query_one("#feed")
        assert last.region.bottom <= feed.region.bottom
        assert last.region.y >= feed.region.y
        await pilot.press("ctrl+t", "down", "e")
        assert isinstance(app.screen, Editor) and app.screen.editor.text == "Older"
        await pilot.press("escape")
        assert app.prompt.value == "Keep my draft."


@pytest.mark.asyncio
async def test_multiline_paste_and_editor(studio):
    app, requests, played = studio
    async with app.run_test() as pilot:
        app.fill("Intro ")
        app.prompt.post_message(events.Paste("one\ntwo\nthree"))
        await pilot.pause()
        assert isinstance(app.screen, Editor)
        assert app.screen.editor.text == "Intro one\ntwo\nthree"
        assert not requests
        await pilot.press("enter", "f", "o", "u", "r", "ctrl+s")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert requests == [("s3-pro-free", "Intro one\ntwo\nthree\nfour")]
        assert len(played) == 1 and not app.prompt.value
        await pilot.press("ctrl+g")
        assert app.screen.editor.text == requests[0][1]
        await pilot.press("escape")
        assert len(requests) == 1


@pytest.mark.asyncio
async def test_stop_during_compare_keeps_files_and_draft(studio, monkeypatch):
    app, requests, played = studio
    app.autoplay = False
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def slow_play(path, notify):
        notify("Playing")
        played.append(path)
        started.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    monkeypatch.setattr(app.output, "send", slow_play)
    async with app.run_test() as pilot:
        await submit(pilot, "First.")
        await submit(pilot, "Second.")
        app.fill("Draft never submitted.")
        await pilot.press("ctrl+t", "space", "enter")
        await asyncio.wait_for(started.wait(), 3)
        assert app.active_card and app.active_card.route == "Playing"
        await pilot.press("escape")
        await asyncio.wait_for(stopped.wait(), 3)
        await pilot.pause()
        assert app.active_card is None and app.job is None
        assert app.prompt.value == "Draft never submitted."
        assert len(played) == 1
        assert len(requests) == 2
        assert len(recordings(app.session)) == 2


@pytest.mark.asyncio
async def test_multiline_or_library_shortcuts_cannot_unmask_key(studio):
    app, requests, _ = studio
    async with app.run_test() as pilot:
        await submit(pilot, "/login")
        app.fill("masked-test-key")
        await pilot.press("ctrl+g", "ctrl+t", "ctrl+o", "ctrl+p", "f4")
        assert app.screen is app.workbench
        assert not requests and not app.history and app.prompt.password
        assert "masked-test-key" not in app.export_screenshot()
        await pilot.press("escape")
        assert not app.prompt.value and not app.prompt.password


@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires optional ffmpeg")
async def test_waveform_tracks_real_samples(tmp_path):
    path = tmp_path / "sample.wav"
    path.write_bytes(tone())
    wave_data = await decode(path)
    assert wave_data is not None
    assert wave_data.seconds == pytest.approx(1.0, abs=0.001)
    assert wave_data.columns(4) == pytest.approx([1, 0, 0.5, 0.5], abs=0.001)
    assert len(wave_data.columns(200)) == 200
    assert timestamp(61.57) == "1:01.5"
    for width in [1, 13, 76, 108]:
        text = waveform(wave_data, width, elapsed=0.5).plain
        for line in text.splitlines():
            assert len(line) == width and line[width // 2] == "┃"
    path.write_bytes(b"not audio")
    assert await decode(path) is None


@pytest.mark.asyncio
async def test_optional_decoder_missing_still_plays(studio, monkeypatch):
    app, requests, played = studio

    async def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(asyncio, "create_subprocess_exec", missing)
    async with app.run_test() as pilot:
        await submit(pilot, "A line.")
        assert len(played) == 1 and app.session[played[0]].waveform is None
        await pilot.press("ctrl+t", "enter")
        await pilot.pause()
        assert len(played) == 2 and len(requests) == 1
        assert len(app.query(TakeCard)) == 1


@pytest.mark.asyncio
async def test_quick_guide_is_responsive_and_previews_without_changing_output(
    studio, monkeypatch
):
    app, requests, played = studio
    app.api.key = ""
    monkeypatch.setattr(playback, "local_available", lambda: True)
    monkeypatch.setattr(playback, "mac_host", lambda: None)
    stopped = asyncio.Event()

    async def preview(self, path, notify):
        assert self.mode == "local" and path.is_file()
        played.append(path)
        notify("Playing")
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    monkeypatch.setattr(playback.Output, "send", preview)
    async with app.run_test() as pilot:
        app.fill("Watch the waves.")
        await pilot.press("f1")
        guide = app.screen
        assert isinstance(guide, Guide)
        for width, height in ((32, 10), (48, 16), (64, 20), (80, 24), (110, 32)):
            await pilot.resize_terminal(width, height)
            panel = guide.query_one("#guide")
            assert 0 <= panel.region.y < panel.region.bottom <= height
            assert 0 <= panel.region.x < panel.region.right <= width
            assert "esc" in displayed_text(panel)
        await pilot.press("right", "t")
        for _ in range(50):
            if guide.wave:
                break
            await pilot.pause(0.02)
        assert guide.wave and guide.testing and guide.mode == "local"
        assert len(played) == 1 and app.output.mode == "auto"
        await pilot.press("right")
        await asyncio.wait_for(stopped.wait(), 1)
        assert not guide.testing and not played[0].exists()
        assert "pair a Mac" in guide.detail
        await pilot.press("escape")
        assert app.prompt.value == "Watch the waves." and app.output.mode == "auto"
        await pilot.press("f1", "right", "enter")
        assert app.output.mode == "local"
        await pilot.press("f1", "l")
        assert app.prompt.password
        await pilot.press("escape")
        assert app.prompt.value == "Watch the waves." and not requests
        await submit(pilot, "/help")
        assert isinstance(app.screen, Guide)
        await pilot.press("f1")
        assert app.screen is app.workbench


@pytest.mark.asyncio
async def test_library_switches_live_audio_in_place_without_overlap(
    studio, monkeypatch
):
    app, requests, played = studio
    folder = Path("takes")
    folder.mkdir()
    paths = [
        folder / f"take-20261215-20440{n}-000000-{model}.wav"
        for n, model in ((2, "s3-pro"), (1, "drama-3"))
    ]
    for path in paths:
        path.write_bytes(tone())
    app.api.key = ""
    active = []
    changes = asyncio.Queue()

    async def expect(action, index):
        assert await asyncio.wait_for(changes.get(), 3) == (action, paths[index])

    async def preview(path, notify):
        assert not active
        active.append(path)
        played.append(path)
        notify("Playing")
        changes.put_nowait(("start", path))
        try:
            await asyncio.Future()
        finally:
            # A real player can take time to stop and drain its pipes.
            await asyncio.sleep(0.08)
            active.remove(path)
            changes.put_nowait(("stop", path))

    monkeypatch.setattr(app.output, "send", preview)
    async with app.run_test() as pilot:
        app.fill("Keep this line.")
        await pilot.press("ctrl+t", "p")
        await expect("start", 0)
        library = app.screen
        assert isinstance(library, Library) and active == [paths[0]]
        assert library.takes[0].title == "2026-12-15   20:44:02"
        await pilot.press("p", "space", "a")
        await expect("stop", 0)
        await expect("start", 0)
        await pilot.press("b")
        await expect("stop", 0)
        await expect("start", 1)
        await pilot.press("a")
        await expect("stop", 1)
        await expect("start", 0)
        assert active == [paths[0]]
        assert played == [paths[0], paths[0], paths[1], paths[0]]
        assert library.index == 1 and library.pin == library.listening == 0
        await pilot.press("ctrl+p")
        await expect("stop", 0)
        assert not active and library.listener is None
        await pilot.press("b")
        await expect("start", 1)
        await pilot.press("escape")
        await expect("stop", 1)
        await pilot.pause()
        assert not active and app.current_take.path == paths[1]
        assert app.screen is app.workbench and app.prompt.value == "Keep this line."
        assert not requests and not app.query(TakeCard)


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [False, True])
async def test_library_to_player_first_paint_covers_the_modal(
    studio, monkeypatch, session
):
    from textual._compositor import LayoutUpdate

    app, _, played = studio
    folder = Path("takes")
    folder.mkdir()
    clip = folder / "take-20261215-204401-000000-drama-3.wav"
    clip.write_bytes(tone())
    async with app.run_test(size=(126, 31)) as pilot:
        if session:
            await submit(pilot, "First take")
        await pilot.press("ctrl+t")
        await app.workers.wait_for_complete()
        await pilot.pause()
        displays = []
        display = app._display

        def observe(screen, renderable):
            if (
                screen is app.workbench
                and renderable is not None
                and not app._batch_count
            ):
                displays.append((type(renderable), screen.query_one("#feed").display))
            return display(screen, renderable)

        monkeypatch.setattr(app, "_display", observe)
        if session:
            await pilot.press("down")
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause(0.14)
        assert played[-1] == clip
        assert displays and displays[0] == (LayoutUpdate, True)


@pytest.mark.asyncio
async def test_library_recovers_from_missing_audio_without_losing_selection(
    studio, monkeypatch
):
    app, requests, played = studio
    Path("takes").mkdir()
    for i in range(2):
        Path(f"takes/take-{i}.wav").write_bytes(tone())

    async def unavailable(path, notify):
        raise ValueError("No output connected.")

    monkeypatch.setattr(app.output, "send", unavailable)
    async with app.run_test(size=(48, 12)) as pilot:
        await pilot.press("ctrl+t", "space", "a")
        assert app.screen.index == 1 and app.screen.pin == 0
        assert "No output" in displayed_text(app.screen.query_one("#preview"))
        assert not app.screen.listener and not requests and not played
        await pilot.press("up")
        assert not app.screen.error


@pytest.mark.asyncio
@pytest.mark.parametrize("next_line", ["", "Start a new line"])
async def test_generation_failure_recovers_without_overwriting_a_new_draft(
    studio, monkeypatch, next_line
):
    app, requests, played = studio
    pending = asyncio.Event()

    async def fail(*args):
        await pending.wait()
        raise ValueError("Try again later.")

    monkeypatch.setattr(app.api, "speak", fail)
    async with app.run_test() as pilot:
        app.fill("Keep this take")
        await pilot.press("enter")
        app.fill(next_line)
        pending.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.prompt.value == (next_line or "Keep this take")
        assert app.script == "Keep this take"
        assert (
            not requests and not played and not app.session and not app.query(TakeCard)
        )


@pytest.mark.asyncio
async def test_short_terminals_and_offline_library(studio, monkeypatch):
    app, requests, played = studio
    folder = Path("takes")
    folder.mkdir()
    for number in range(22):
        (folder / f"take-{number:02}.mp3").write_bytes(b"audio")

    async def peaks(path):
        return Waveform(1.3, np.array([0.2, 0.45, 0.65, 0.9, 0.1]))

    app.api.key = ""
    monkeypatch.setattr(takes, "decode", peaks)
    async with app.run_test() as pilot:
        for width, height in [(32, 10), (48, 16), (80, 24), (112, 32)]:
            await pilot.resize_terminal(width, height)
            await pilot.press("ctrl+t", "end")
            assert app.screen.index == 21 and app.take_count == 22
            for selector in (
                "#library-title",
                "#library-keys",
                "#recordings",
                "#preview",
            ):
                widget = app.screen.query_one(selector)
                assert widget.region.y >= 0 and widget.region.bottom <= height
                assert widget.region.width > 0 and widget.region.height > 0
            await pilot.press("escape", "ctrl+g")
            assert app.screen.editor.region.height >= 1
            assert app.screen.query_one("#editor-keys").region.bottom <= height
            await pilot.press("escape")
            await submit(pilot, "/play 2")
            assert app.prompt.region.bottom <= height
            assert (
                app.query(TakeCard).last().region.bottom
                <= app.query_one("#feed").region.bottom
            )
            assert played[-1].name == "take-20.mp3"
        assert not requests


@pytest.mark.parametrize(
    "name, expected",
    [("s3", "s3-pro-free"), ("S3 Pro", "s3-pro"), ("Drama 3", "drama-3")],
)
def test_model_aliases_from_shell(name, expected, monkeypatch, tmp_path):
    selected = []

    async def speak(self, text, voice, model, rate, path):
        selected.append(model)
        return path

    monkeypatch.setattr("fish_audio_cli.load_key", lambda: "")
    monkeypatch.setattr(Fish, "speak", speak)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "fish-audio",
            "say",
            "line",
            "--model",
            name,
            "--no-play",
            "-o",
            str(tmp_path / "clip.wav"),
        ],
    )
    main()
    assert selected == [expected]


@pytest.mark.asyncio
async def test_player_and_camera_share_one_playback(studio, monkeypatch):
    from fish_audio_cli.scene import Cinema

    app, requests, played = studio
    app.autoplay = False
    started = asyncio.Event()
    finished = asyncio.Event()

    async def wait_for_stop(path, notify):
        played.append(path)
        notify("Playing")
        started.set()
        await finished.wait()

    monkeypatch.setattr(app.output, "send", wait_for_stop)
    async with app.run_test(size=(100, 30)) as pilot:
        await submit(pilot, "Test clip.")
        take = next(iter(app.session.values()))
        take.waveform = Waveform(4, np.ones(400))
        app.fill("My draft")
        await pilot.press("ctrl+p")
        await asyncio.wait_for(started.wait(), 2)
        await pilot.press("f2")
        await pilot.pause(0.15)
        camera = app.screen
        assert isinstance(camera, Cinema) and camera.bar.display
        assert len(camera.view.levels) == 14
        assert max(camera.view.levels) == 1
        await pilot.press("escape")
        assert app.active_card and app.prompt.value == "My draft"
        await pilot.press("f2", "space", "ctrl+p")
        await pilot.pause()
        assert not app.screen.bar.display
        assert app.job is None
        await pilot.press("ctrl+p")
        await pilot.pause(0.1)
        assert app.screen.bar.display
        assert len(requests) == 1 and len(played) == 2
        await pilot.press("f4", "right")
        assert isinstance(app.screen, Appearance)
        finished.set()
        await app.workers.wait_for_complete()
        await pilot.press("enter")
        assert isinstance(app.screen, Cinema)
        assert not app.screen.bar.display and not app.screen.view.playing
        assert app.screen.view.look.colors == PALETTES["Sunset"]
        await pilot.press("escape")
        assert app.prompt.value == "My draft"


@pytest.mark.asyncio
async def test_partial_repeat_requires_deliberate_submit(studio):
    app, requests, _ = studio
    async with app.run_test() as pilot:
        await submit(pilot, "/model s3 pro")
        await submit(pilot, "Sample.")
        await pilot.press("ctrl+o")
        assert app.options[app.selected][0] == "/model s3-pro"
        await pilot.press("escape")
        await submit(pilot, "/ag")
        assert app.prompt.value == "/again" and len(requests) == 1
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        assert requests == [("s3-pro", "Sample.")] * 2


@pytest.mark.asyncio
async def test_can_edit_while_playing_without_double_submission(studio, monkeypatch):
    app, requests, _ = studio
    on_air, done = asyncio.Event(), asyncio.Event()

    async def wait_for_end(path, notify):
        notify("Playing")
        on_air.set()
        await done.wait()

    monkeypatch.setattr(app.output, "send", wait_for_end)
    async with app.run_test() as pilot:
        app.fill("First")
        await pilot.press("enter")
        await asyncio.wait_for(on_air.wait(), 3)
        app.prompt.post_message(events.Paste("Second\nscript"))
        await pilot.pause()
        assert isinstance(app.screen, Editor)
        await pilot.press("ctrl+s")
        assert len(requests) == 1 and app.screen.editor.text == "Second\nscript"
        done.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("ctrl+s")
        await app.workers.wait_for_complete()
        assert [r[1] for r in requests] == ["First", "Second\nscript"]


@pytest.mark.asyncio
async def test_timeout_leaves_no_file_or_automatic_retry(tmp_path):
    attempts = []

    def timed_out(request):
        attempts.append(request.headers["model"])
        raise httpx.ReadTimeout("")

    api = Fish("sample", httpx.MockTransport(timed_out))
    with pytest.raises(ValueError, match="timed out on drama-3"):
        await api.speak("Test", None, "drama-3", 1, tmp_path / "test.mp3")
    assert attempts == ["drama-3"]
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_same_voice_through_repeats_model_switches_and_restart(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    received = []

    def handle(request):
        payload = json.loads(request.content)
        received.append((request.headers["model"], payload["reference_id"]))
        return httpx.Response(200, content=tone())

    api = Fish("test", httpx.MockTransport(handle))
    first = Studio(api)
    first.autoplay = False
    first.fmt = "wav"
    async with first.run_test() as pilot:
        await submit(pilot, "One.")
        await submit(pilot, "/again")
        await submit(pilot, "/voice studio-voice")
        await submit(pilot, "/voice 3")  # No search results, keep current choice.
        await submit(pilot, "/voice not an id")
        assert first.voice == "studio-voice"
        await submit(pilot, "Two.")
        await submit(pilot, "/model s3 pro")
        await submit(pilot, "/again")
        await submit(pilot, "/model drama 3")
        await submit(pilot, "/again")
    second = Studio(api)
    second.autoplay = False
    second.fmt = "wav"
    async with second.run_test() as pilot:
        assert second.voice == "studio-voice" and second.model == "drama-3"
        await submit(pilot, "Three.")
        await submit(pilot, "/voice default")
        assert Voice.load() == Voice()
        await submit(pilot, "/again")
    assert received == [
        ("s3-pro-free", Voice.id),
        ("s3-pro-free", Voice.id),
        ("s3-pro-free", "studio-voice"),
        ("s3-pro", "studio-voice"),
        ("drama-3", "studio-voice"),
        ("drama-3", "studio-voice"),
        ("drama-3", Voice.id),
    ]


@pytest.mark.asyncio
async def test_whale_editor_previews_without_touching_draft_or_voice(studio):
    app, requests, _ = studio
    async with app.run_test(size=(106, 30)) as pilot:
        await submit(pilot, "/voice steady")
        app.fill("Keep this draft")
        await pilot.press("f4", "right", "down", "w", "s", "c")
        editor = app.screen
        assert isinstance(editor, Appearance)
        assert editor.look == WhaleStyle(PALETTES["Sunset"], "Glass", False, False)
        assert editor.hexes.has_focus
        editor.hexes.value = "#ff7 abc,#0044ff"
        await pilot.pause()
        custom = WhaleStyle(("#ffff77", "#aabbcc", "#0044ff"), "Glass", False, False)
        assert editor.view.look == custom
        assert app.look == DEFAULT_LOOK and not (config_dir() / "whale.json").exists()
        await pilot.press("enter")
        assert app.screen is app.workbench
        assert app.prompt.value == "Keep this draft" and app.prompt.has_focus
        assert all(view.look == custom for view in app.query(WhaleView))
        assert app.look == WhaleStyle.load() == custom
        await pilot.press("f4", "r")
        assert app.screen.look.colors == custom.colors[::-1]
        await pilot.press("c")
        app.screen.hexes.value = "#oops"
        await pilot.press("enter")
        assert app.screen.hexes.has_focus and WhaleStyle.load() == custom
        await pilot.press("escape", "escape")
        assert app.screen is app.workbench and app.look == custom
        assert app.prompt.value == "Keep this draft" and not requests
    reopened = Studio(Fish(""))
    assert reopened.look == custom and reopened.voice == "steady"


@pytest.mark.asyncio
async def test_theme_commands_and_recall_last_custom_gradient(studio):
    app, requests, _ = studio
    async with app.run_test() as pilot:
        await submit(pilot, "/gradient #FC3 #c48")
        custom = app.look
        assert custom.name == "Custom" and custom.colors == ("#ffcc33", "#cc4488")
        await submit(pilot, "/theme lagoon")
        assert app.look.name == "Lagoon"
        await submit(pilot, "/theme")
        await pilot.press("left")
        assert app.screen.look == custom
        await pilot.press("escape")
        assert WhaleStyle.load().name == "Lagoon"
        await submit(pilot, "/theme custom")
        assert WhaleStyle.load() == custom
        await submit(pilot, "/theme #f00")
        assert app.look == WhaleStyle.load() == custom
        await pilot.press("f4", "0", "enter")
        assert app.look == WhaleStyle.load() == DEFAULT_LOOK
        assert not requests


@pytest.mark.asyncio
async def test_whale_editor_sizes_and_shortcuts(studio):
    app, _, _ = studio
    async with app.run_test() as pilot:
        await pilot.press("f4")
        for w, h in [(32, 10), (48, 16), (80, 24), (125, 31)]:
            await pilot.resize_terminal(w, h)
            await pilot.pause()
            editor = app.screen
            assert editor.view.size.height >= 4
            keys = editor.query_one("#style-keys")
            assert "c " in displayed_text(keys)
            assert keys.region.bottom <= h
            await pilot.press("c")
            assert editor.hexes.region.right <= w
            await pilot.press("escape")
            assert not editor.hexes.has_focus
        await pilot.press("escape")
        assert app.screen is app.workbench


@pytest.mark.asyncio
async def test_exact_model_names_and_retake_shortcut(studio):
    app, requests, played = studio
    async with app.run_test(size=(80, 24)) as pilot:
        await submit(pilot, "/model s3 pro ")
        assert app.model == "s3-pro"
        assert app.query_one("#logo").display
        await submit(pilot, "Keep the voice.")
        await submit(pilot, "/model drama3")
        assert app.model == "drama-3"
        await submit(pilot, "/model unlisted")
        assert app.model == "drama-3"
        await pilot.press("ctrl+p")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(requests) == 1 and played[0] == played[1]
        await pilot.press("ctrl+r")
        assert app.prompt.value == "Keep the voice." and len(requests) == 1
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        assert requests == [(name, "Keep the voice.") for name in ("s3-pro", "drama-3")]
        assert app.session[played[-1]].model == "drama-3"
        app.fill("Do not replace this.")
        await pilot.press("ctrl+r")
        assert app.prompt.value == "Do not replace this."


@pytest.mark.asyncio
async def test_replay_follows_the_selected_saved_take_after_restart(studio):
    app, requests, played = studio
    older, latest = (
        Path(f"takes/take-20261215-200000-{number:06}-{model}.wav")
        for number, model in enumerate(("s3-pro", "drama-3"))
    )
    older.parent.mkdir()
    for path in (older, latest):
        path.write_bytes(tone())
    async with app.run_test(size=(126, 31)) as pilot:
        await pilot.press("ctrl+t", "down", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert played == [older]
        await pilot.press("ctrl+o", "down", "down", "enter", "ctrl+p")
        await app.workers.wait_for_complete()
        assert app.model == "drama-3"
        assert played == [older, older]
        await pilot.press("f2", "ctrl+p")
        await app.workers.wait_for_complete()
        assert played == [older] * 3 and not requests
        assert app.current_take.model == "s3-pro"


@pytest.mark.asyncio
async def test_feed_paints_the_latest_take_in_full_on_every_frame(studio, monkeypatch):
    app, _, _ = studio
    async with app.run_test(size=(126, 31)) as pilot:
        feed = app.query_one("#feed")
        frames = []

        def observe():
            if feed.display and feed.region and isinstance(feed.children[-1], TakeCard):
                card = feed.children[-1]
                lines = [card.render_line(y).text for y in range(card.size.height)]
                frames.append(
                    (
                        card.take.text,
                        card.region.bottom - feed.region.bottom,
                        [line.strip() for line in lines if line.strip()],
                    )
                )

        monkeypatch.setattr(app, "post_display_hook", observe)
        scripts = ("First take", "Second take", "Third take")
        for script in scripts:
            await submit(pilot, script)
        assert {frame[0] for frame in frames} == set(scripts)
        await submit(pilot, "/clear")
        await pilot.press("ctrl+t", "down", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert frames[-1][0] == "Second take"
        for script, offset, lines in frames:
            assert offset == 0, (script, offset, lines)
            assert lines[1] == script
            assert lines[-1].startswith(("Rendering", "Playing", "✓"))


@pytest.mark.asyncio
async def test_picker_during_render_and_playback_keeps_active_take_stable(
    studio, monkeypatch
):
    app, requests, _ = studio
    rendering, send_audio = asyncio.Event(), asyncio.Event()
    playing, finish = asyncio.Event(), asyncio.Event()
    original = app.api.speak

    async def delayed(*args):
        rendering.set()
        await send_audio.wait()
        return await original(*args)

    async def hold(path, notify):
        notify("Playing")
        playing.set()
        await finish.wait()

    monkeypatch.setattr(app.api, "speak", delayed)
    monkeypatch.setattr(app.output, "send", hold)
    async with app.run_test(size=(116, 31)) as pilot:
        app.fill("First take")
        await pilot.press("enter")
        await asyncio.wait_for(rendering.wait(), 3)
        await pilot.pause()
        card = app.active_card
        original_geometry = (app.monitor.region, card.region)
        assert card.generating and "Rendering" in card.render().plain
        app.fill("Next draft")
        await pilot.press("ctrl+o", "down")
        assert app.options[app.selected][0] == "/model s3-pro"
        assert (app.monitor.region, card.region) == original_geometry
        await pilot.press("enter")
        assert app.model == "s3-pro" and app.prompt.value == "Next draft"
        send_audio.set()
        await asyncio.wait_for(playing.wait(), 3)
        await pilot.pause()
        assert "Playing" in card.render().plain and card.take.model == "s3-pro-free"
        assert (app.monitor.region, card.region) == original_geometry
        await pilot.press("ctrl+o", "down", "escape")
        assert app.model == "s3-pro" and app.active_card is card
        await pilot.press("ctrl+o", "down")
        finish.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.options[app.selected][0] == "/model drama-3"
        await pilot.press("enter")
        assert app.model == "drama-3" and app.prompt.value == "Next draft"
        await submit(pilot, app.prompt.value)
        assert requests == [("s3-pro-free", "First take"), ("drama-3", "Next draft")]


@pytest.mark.asyncio
async def test_batched_picker_keys_stay_in_order(studio):
    app, requests, _ = studio
    async with app.run_test() as pilot:
        app.fill("An untouched draft.")
        await pilot.pause()
        # No pilot.press() pauses here. A PTY may supply the whole shortcut
        # sequence before the first key can bubble up to app-level bindings.
        for arrows, expected in [
            (["down"], "s3-pro"),
            (["down"], "drama-3"),
            (["up", "up"], "s3-pro-free"),
            (["down", "down"], "drama-3"),
            (["up"], "s3-pro"),
        ]:
            for key in ("ctrl+o", *arrows, "enter"):
                app.prompt.post_message(events.Key(key, None))
            await pilot.pause()
            assert app.model == expected
            assert app.prompt.value == "An untouched draft."
            assert not app.options and not requests
        app.prompt.post_message(events.Key("ctrl+o", None))
        app.prompt.post_message(events.Key("down", None))
        await pilot.pause()
        assert app.options[app.selected][0] == "/model drama-3"
        await pilot.press("escape")
        assert app.model == "s3-pro" and app.prompt.value == "An untouched draft."
