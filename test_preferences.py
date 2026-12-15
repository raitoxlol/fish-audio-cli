"""Persistence, command-line overrides and geometric detail in the terminal."""

import json
import sys

import httpx
import numpy as np
import pytest

from fish_audio_cli import main
from fish_audio_cli.api import Fish
from fish_audio_cli.appearance import custom_look
from fish_audio_cli.brand import gradient
from fish_audio_cli.ocean import WATER, raster
from fish_audio_cli.pixels import logo_pixels
from fish_audio_cli.player import waveform
from fish_audio_cli.preferences import (
    DEFAULT_LOOK,
    Voice,
    WhaleStyle,
    config_dir,
    parse_colors,
)
from fish_audio_cli.studio import Studio
from fish_audio_cli.takes import Waveform


def test_shell_shares_saved_voice_and_override_is_temporary(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.chdir(tmp_path)
    requests = []

    def handle(request):
        requests.append(json.loads(request.content)["reference_id"])
        return httpx.Response(200, content=b"audio")

    monkeypatch.setattr("fish_audio_cli.load_key", lambda: "fixture")
    monkeypatch.setattr(
        "fish_audio_cli.Fish", lambda key: Fish(key, httpx.MockTransport(handle))
    )

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["fish-audio", *args])
        main()

    run("voice")
    assert "Hannah" in capsys.readouterr().out
    run("say", "A", "--no-play")
    run("voice", "personal")
    assert Studio(Fish("")).voice == "personal"
    run("say", "B", "--no-play")
    run("say", "C", "--no-play", "--voice", "guest")
    run("say", "D", "--no-play")
    assert requests == [Voice.id, "personal", "guest", "personal"]
    assert Voice.load().id == "personal"
    run("voice", "default")
    assert Voice.load() == Voice()


def test_preference_files_are_independent_and_private():
    voice = Voice("speaker", "Ocean")
    voice.save()
    style = custom_look(DEFAULT_LOOK, "#742,#a98,#07a")
    style.save()
    folder = config_dir()
    assert {f.name for f in folder.iterdir()} == {"voice.json", "whale.json"}
    assert all(f.stat().st_mode & 0o777 == 0o600 for f in folder.iterdir())
    assert json.loads((folder / "voice.json").read_text()) == {
        "id": "speaker",
        "name": "Ocean",
    }
    (folder / "whale.json").write_text('{"colors": ["#bad"]}')
    app = Studio(Fish(""))
    assert app.voice == "speaker" and app.look == DEFAULT_LOOK
    assert len(app.startup_warnings) == 1
    style.save()
    (folder / "voice.json").write_text('{"id":"other"}')
    app = Studio(Fish(""))
    assert app.voice == Voice.id and app.look == style
    assert len(app.startup_warnings) == 1


@pytest.mark.parametrize(
    "colors",
    ["#abc", "1234 5678", "zzZ 000", "#abcd00 1234567", "aaa bbb ccc ddd eee fff"],
)
def test_reject_invalid_gradients(colors):
    with pytest.raises(ValueError):
        parse_colors(colors)


def test_gradient_stops_align_with_waveform():
    colors = parse_colors("#F00, 00ff00, 00F")
    assert [gradient(colors, t) for t in (0, 0.5, 1)] == [
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
    ]
    wave = waveform(Waveform(2, np.ones(20)), 3, rows=1, colors=colors)
    assert tuple(span.style for span in wave.spans) == colors


def test_sharp_edges_preserve_color_and_silhouette():
    def whale(style):
        return logo_pixels(100, 24, 0, 0, 0, (), style)

    white = whale(WhaleStyle(("#fff", "#fff")))
    red = whale(WhaleStyle(("#f00", "#f00")))
    assert {k: s.text for k, s in white.items()} == {k: s.text for k, s in red.items()}
    _, covered = raster(100, 48, 0, 0, 0, (), DEFAULT_LOOK.colors)
    # Every partially covered cell must be drawn with the exact background
    # and a bright stroke. A ghosted edge would contain a mix of both.
    count = 0
    for (y, x), segment in white.items():
        if covered[8 * y : 8 * y + 8, 4 * x : 4 * x + 4].all():
            continue
        shades = [segment.style.color.triplet, segment.style.bgcolor.triplet]
        shades.remove(WATER)
        assert min(shades[0]) >= 83
        count += 1
    assert count > 100
    assert all(0 < x < 99 and 0 < y < 23 for y, x in white)


def test_small_terminal_uses_braille_large_terminal_keeps_selected_finish():
    def glyphs(width, rows, finish):
        view = logo_pixels(width, rows, 1.7, 0.27, -0.12, (), WhaleStyle(finish=finish))
        return {seg.text for seg in view.values()}

    assert glyphs(36, 10, "Sharp") == glyphs(36, 10, "Dots")
    assert glyphs(80, 7, "Sharp") == glyphs(80, 7, "Dots")
    assert glyphs(80, 15, "Glass") == {"▀"}
    assert "▌" in glyphs(80, 15, "Sharp")
    assert all(0x2800 < ord(char) <= 0x28FF for char in glyphs(80, 15, "Dots"))
