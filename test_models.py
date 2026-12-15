"""Model selection, requests, and recovery from saved filenames."""

import json
import sys
from pathlib import Path

import httpx
import pytest

from fish_audio_cli import main
from fish_audio_cli.api import Fish
from fish_audio_cli.commands import completions
from fish_audio_cli.models import MODELS, model_id
from fish_audio_cli.player import description
from fish_audio_cli.preferences import SpeechModel, Voice, config_dir
from fish_audio_cli.takes import recordings, saved_take


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("s3", "s3-pro-free"),
        (" S3   Free ", "s3-pro-free"),
        ("s3pro", "s3-pro"),
        ("S3 Pro ", "s3-pro"),
        ("S3_PRO", "s3-pro"),
        ("drama3", "drama-3"),
        ("Drama 3", "drama-3"),
        ("s2.1 free", "s2.1-pro-free"),
    ],
)
def test_matching_model_is_highlighted(typed, expected):
    assert model_id(typed) == expected
    assert completions("/model " + typed, [])[0][0] == "/model " + expected


def test_exact_api_names_are_never_shadowed():
    for identifier in MODELS:
        assert model_id(identifier) == identifier
        assert completions("/model " + identifier, [])[0][0] == "/model " + identifier
    assert completions("/model s3 pro ", []) == [("/model s3-pro", "API credit")]
    assert completions("/model unknown", []) == []


def test_shell_model_selection_and_one_off_override(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    requests = []

    def handle(request):
        assert request.url.path == "/v1/tts"
        requests.append(
            (request.headers["model"], json.loads(request.content)["reference_id"])
        )
        return httpx.Response(200, content=b"audio")

    monkeypatch.setattr("fish_audio_cli.load_key", lambda: "fixture")
    monkeypatch.setattr(
        "fish_audio_cli.Fish", lambda key: Fish(key, httpx.MockTransport(handle))
    )

    def command(*args):
        monkeypatch.setattr(sys, "argv", ["fish-audio", *args])
        main()
        return capsys.readouterr().out.strip()

    Voice("horizon", "Horizon").save()
    assert "s3-pro-free" in command("model")
    assert "drama-3" in command("model", "Drama", "3")
    listing = command("models")
    assert all(model in listing for model in MODELS)
    assert "✓ Drama 3" in listing
    one = Path(command("say", "First", "--no-play"))
    two = Path(command("say", "Second", "--no-play", "--model", "S3 Pro"))
    three = Path(command("say", "Third", "--no-play"))
    with pytest.raises(SystemExit):
        command("model", "missing")
    with pytest.raises(SystemExit):
        command("say", "Invalid", "--model", "bogus", "--no-play")
    assert requests == [
        ("drama-3", "horizon"),
        ("s3-pro", "horizon"),
        ("drama-3", "horizon"),
    ]
    assert SpeechModel.load().id == "drama-3"
    assert json.loads((config_dir() / "model.json").read_text()) == {"id": "drama-3"}
    assert all(path.is_file() for path in (one, two, three))
    assert {take.path: take.model for take in recordings({})} == {
        one: "drama-3",
        two: "s3-pro",
        three: "drama-3",
    }
    # No invented speaker, speed or transcript for an older session.
    restored = saved_take(two)
    assert not restored.text and not restored.voice
    assert description(restored, 90).plain == "S3 Pro  ·  MP3"
    assert not saved_take(Path("take-01-drama-3.mp3")).model
    assert not saved_take(Path("take-20261212-013000-321321-unknown.mp3")).model


@pytest.mark.asyncio
async def test_model_failure_never_falls_back(tmp_path):
    attempts = []

    def handle(request):
        attempts.append(request.headers["model"])
        return httpx.Response(402)

    client = Fish("fixture", httpx.MockTransport(handle))
    path = tmp_path / "sample.mp3"
    for model in ("unknown", "drama-3"):
        with pytest.raises(ValueError):
            await client.speak("Hello", Voice.id, model, 1, path)
    assert attempts == ["drama-3"]
    assert not path.exists()
