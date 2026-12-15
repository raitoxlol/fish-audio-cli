# Fish Audio Studio

Write a line, hear it aloud, then compare two takes without leaving your terminal. Keep the same voice across models, review waveforms and replay saved audio offline.

An independent client for [Fish Audio](https://fish.audio/). The official CLI is [`fa`](https://github.com/fishaudio/fish-audio-cli).

![Fish Audio Studio with its 3D whale and speech prompt](docs/studio.png)

## Install

Use [uv](https://docs.astral.sh/uv/) with Python 3.11 or later. The [v0.1.0 release](https://github.com/raitoxlol/fish-audio-cli/releases/tag/v0.1.0) includes a wheel, a source archive and SHA-256 checksums.

```sh
uv tool install https://github.com/raitoxlol/fish-audio-cli/releases/download/v0.1.0/fish_audio_cli-0.1.0-py3-none-any.whl
fish-audio
```

If your shell can't find `fish-audio`, run `uv tool update-shell` and restart your terminal. Check the install with `fish-audio --version`.

Use a true-color terminal with a font that includes Braille and block characters. Install mpv, ffplay or afplay for local sound. FFmpeg enables waveform and duration analysis. Playback works without it for formats supported by your player.

## First take

Try **F2** for the whale camera or **F4** for the gradient editor without an account. For speech, you'll need a [Fish Audio API key](https://fish.audio/app/api-keys).

1. Open `fish-audio`. Type `/login`, press Enter, then paste your API key into the masked prompt. The app verifies the key and saves it to the Linux keyring when available. Otherwise the studio keeps it for this session. See [Sign-in](#sign-in) for other options.
2. Type a line and press Enter. Fish Audio receives the text and generates an MP3 using [Hannah](https://fish.audio/m/9a9cf47702da476aa4629e2506d4a857) and `s3-pro-free` on first use. Other models and transcription may consume API credit. See [Fish Audio's quickstart](https://docs.fish.audio/developer-guide/getting-started/quickstart).
3. New takes play automatically. Press **Ctrl+P** to replay or stop the current recording. Files stay in `./takes` under the launch directory.

## Keep the same voice

Search with `/voices River` or `/voices --mine`. Select a result with the arrow keys and Enter, or type `/voice 1` to save the first match. The composer shows your choice. The studio sends the same [voice ID](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech) with every take, including `/again` and takes made after switching models or restarting. Timing and intonation can still vary.

The shell and studio share the selection. Run `fish-audio voice` to see it or `fish-audio voice ID` to change it. Use `fish-audio say "Hello" --voice ID` for a single take. Use `/voice default` or `fish-audio voice default` to return to Hannah.

## Compare two performances

1. Type a line and press **Enter**. Use **Ctrl+G** for a longer script. Pasting multiple lines into the prompt opens the editor with the entire text. **Ctrl+S** generates speech, and **Esc** returns to your original draft.
2. Press **Ctrl+O** to choose a model and **Enter** to save it. Press **Ctrl+R** in an empty prompt to recall the last script. Review the voice and model, then press **Enter** to generate a new take. For a multiline script, press **Ctrl+S** in the editor. You can also type `/again` to request a new take immediately. Both methods use the current settings.
3. Press **Ctrl+T** to browse your audio. Use the arrows to highlight a recording, press **Space** to pin it as A, move to B and press **Enter** to play both. Press **E** to edit a script recorded in this session.
4. For a quick comparison, `/compare` plays the last two takes, older first. Use `/compare 3 1` for any two entries by number. Playback and comparison reuse local files and do not need API credit.

The browser reads `take-*` audio files from `./takes`, newest filename first. New filenames include the requested model ID, so the model label survives a restart. Script text, speaking rate and the voice used for each recording stay in memory. Earlier sessions show filenames. The waveform uses peaks decoded from the saved file. The playhead estimates position from elapsed time, so a remote player may start slightly later.

![Two takes in Fish Audio Studio](docs/comparison.png)

### Model names

The composer shows the model for the **next** generation. Each take keeps the model it was recorded with, even if you open **Ctrl+O** during rendering or playback. **Ctrl+P** always replays the saved audio. Use **Ctrl+R** followed by **Enter** to hear the same line through a different model.

The studio and `fish-audio say` share your saved model, including paid choices. Check it with `fish-audio model`, list the options with `fish-audio models`, or save a choice with `fish-audio model drama3`. To override it once use `fish-audio say "Hello" --model s3`. Restore the free default with `/model s3` or `fish-audio model s3`.

Fish Audio describes [S3 Free and S3 Pro as two tiers of the same model](https://docs.fish.audio/developer-guide/getting-started/quickstart). The CLI sends the exact [TTS model header](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech) below and keeps the speaker ID separate. Failed requests never switch models or retry automatically. Existing S1 and S2 models remain available.

| Studio | Input | API model |
| --- | --- | --- |
| S3 Free (default) | `s3` or `s3-pro-free` | `s3-pro-free` |
| S3 Pro | `s3 pro`, `s3pro` or `s3-pro` | `s3-pro` |
| Drama 3 | `drama 3`, `drama3` or `drama-3` | `drama-3` |

![The model picker shows the saved selection, each API model ID and credit use](docs/models.png)

## Playback over SSH

The studio and `fish-audio say` autoplay by default. If you SSH into the host from a paired Mac, the app sends the audio back over SSH and runs macOS `afplay`. It removes the temporary recording after playback. The API key stays on the host. MP3 and WAV play directly. Opus requires ffmpeg on the host.

To pair a Mac, set `mac_host = "my-mac"` in `~/.config/fish-audio-cli/playback.toml` on the host. The SSH alias must already work without prompts and have a numeric HostName matching the Mac's incoming SSH address. When the address doesn't match, automatic playback uses the host's local audio output via mpv, ffplay or afplay. A dummy sink reports an error.

Use `/output mac` to explicitly play through the paired Mac from another session, `/output local` for host audio, or `/output auto` for automatic routing. Use `/autoplay off` to save silently and `/autoplay on` to resume.

## Whale camera

The welcome screen pans across a 3D rendering of the [Fish Audio](https://fish.audio/) waveform logo. Full-screen mode orbits the mark every 16 seconds. The default Sharp finish uses fractional Unicode blocks to keep the edges in focus. Small views use Braille dots to preserve the spaces between strokes. The camera works without an API key or GPU.

- **F2** or `/whale` opens the full-screen view. During playback the logo lights up in response to the recorded voice. **Ctrl+P** stops or replays the current take, including an older recording selected in the library. On a fresh launch it plays the newest file. The draft stays in the studio.
- **← / →** orbit the whale. **↑ / ↓** tilt the camera. **Space** pauses or resumes motion. You can still steer while paused.
- **Esc** or **F2** returns to the studio while audio continues. Pause first to keep your chosen angle. **F3** pauses or resumes motion from the welcome screen.

### Customize the whale

Press **F4** from the studio or the full-screen camera, or type `/theme`. Changes preview immediately. Press **Enter** to save or **Esc** to back out. Your draft stays in place.

![Sunset gradient in the whale editor](docs/whale-style.png)

| Keys | Action |
| --- | --- |
| **← / →** | Choose Lagoon, Sunset, Orchid, Kelp, Ember, Glacier, Pearl or your last custom gradient |
| **C** | Enter two to five hex colors, e.g. `#fd8 #ff5685 #a8f`. Press **Enter** to save or **Esc** to leave the color field |
| **R** | Reverse the gradient |
| **↑ / ↓** | Choose Sharp, soft Glass or Dots |
| **W / S** | Toggle waves or stars independently |
| **Space** | Pause the preview to inspect an angle |
| **0** | Reset the appearance, including the custom gradient, when saved |

To skip the editor, use `/theme sunset` or `/theme #fd8 #ff5685 #a8f`. The whale, water, logo and audio waveforms share the gradient. Switching to a preset keeps your last custom colors available through `/theme custom`. Use `/theme default` to reset the appearance.

The studio stores the model ID in `model.json`, the voice ID and name in `voice.json` and appearance in `whale.json` under `~/.config/fish-audio-cli/` or `$XDG_CONFIG_HOME/fish-audio-cli/`. These files contain no scripts or API keys.

## Studio commands

Type `/` to browse commands. Use arrows to select, Tab to complete and Enter to run. Outside the menu, arrows recall session history. Page Up and Page Down scroll, Esc cancels or clears the prompt, and Ctrl+Q quits.

| Command | Action |
| --- | --- |
| `/voices River` or `/voices --mine` | Search up to eight results and choose with the arrow keys |
| `/voice 2` | Remember a result by number. Also accepts a voice ID or `default` |
| `/theme`, `/gradient` | Preview and save the whale's appearance |
| `/model`, `/model s3 pro` | Choose and save the speech engine for future takes |
| `/speed 1.15` | Set speaking rate from 0.5 to 2 |
| `/format wav` | Choose MP3, WAV or Opus |
| `/takes`, `/play 2` | Browse recordings or play the second newest |
| `/compare 2 1` | Play two saved takes in the specified order |
| `/edit`, `/again` | Edit the previous script or generate a new take with it |
| `/autoplay off` | Disable automatic playback for this session |
| `/output auto` | Choose auto, local or Mac playback |
| `/transcribe ./meeting.wav` | Upload an audio file to Fish Audio and display the transcript |
| `/clear` | Return to the whale welcome screen and keep history and files |

## Sign-in

Both the studio and the shell commands use the same key. On Linux, saved sign-in requires `secret-tool` and an unlocked Secret Service keyring. If the keyring is unavailable, the studio keeps the key for this session only. For other systems and headless use, `FISH_API_KEY` takes precedence on launch.

- `fish-audio login` prompts for a key and verifies it with [Fish Audio](https://docs.fish.audio/api-reference/endpoint/apikey/get-self-api-key) before saving. An invalid key leaves the previous login intact.
- `fish-audio status` checks authentication without requesting speech.
- `fish-audio logout` or `/logout` removes the saved key locally. To revoke a key, visit [API Keys](https://fish.audio/app/api-keys).

## Shell commands

After sign-in, run these directly. For multiline scripts, use stdin. The output extension selects the format. Existing files are preserved. For scripts use `--no-play` to exit after saving.

```sh
fish-audio voices --mine
fish-audio voice
fish-audio models
fish-audio say "Welcome back." --model s3 --speed 0.95
fish-audio say - -o narration.wav --no-play < script.txt
fish-audio play narration.wav
fish-audio transcribe narration.wav > transcript.txt
```

## Development

From a checkout, run `uv run fish-audio` to open the studio. Run `uv run pytest`, `uv run ruff check` and `uv build` to test and package it. Tests use mock HTTP responses, generated PCM samples and headless terminal input. They require no account or API credit. The decode test runs when FFmpeg is installed.
