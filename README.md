# Fish Audio Studio

A terminal workspace for writing and auditioning speech. Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). Run `uv run fish-audio` from this checkout. For a standalone install, use `uv tool install .`.

1. Open `fish-audio`. Enter `/login`, press Enter, then paste a [Fish Audio API key](https://fish.audio/app/api-keys) into the masked prompt. The key lasts for the session. The TUI and CLI also read `FISH_API_KEY`.
2. Type a line and press Enter. Fish Audio receives the text and generates an MP3 using the default voice and `s3-pro-free`. Other models and transcription may consume API credit. See [Fish Audio's quickstart](https://docs.fish.audio/developer-guide/getting-started/quickstart).
3. Press Ctrl+P to listen on the machine running the app. Playback uses mpv, ffplay or afplay. Files stay in `./takes` under the launch directory.

Type `/` to browse commands. Use arrows to select, Tab to complete and Enter to run. Outside the menu, arrows recall session history. Page Up and Page Down scroll, Esc cancels or clears the prompt, and Ctrl+Q quits.

| Command | Action |
| --- | --- |
| `/voices River` or `/voices --mine` | Search up to eight results and choose with the arrow keys |
| `/voice 2` | Select a result by number. Also accepts a model ID or `default` |
| `/model` | Choose the speech engine |
| `/speed 1.15` | Set speaking rate from 0.5 to 2 |
| `/format wav` | Choose MP3, WAV or Opus |
| `/takes`, `/play 2` | List the latest 20 takes or play one by recency |
| `/transcribe ./meeting.wav` | Upload an audio file to Fish Audio and display the transcript |
| `/clear` | Clear the screen while keeping session history and files |

## Shell commands

With FISH_API_KEY set, run these directly. For multiline scripts, use stdin. The output extension selects the format. Existing files are preserved.

```sh
fish-audio voices --mine
fish-audio say "Welcome back." --speed 0.95 --play
fish-audio say - -o narration.wav < script.txt
fish-audio transcribe narration.wav > transcript.txt
```

## Development

Run `uv run pytest`, `uv run ruff check` and `uv build`. Tests use mock HTTP responses and headless terminal input. They require no account or API credit.
