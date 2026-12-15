# Fish Audio Studio

![Fish Audio Studio with its 3D whale and speech prompt](docs/studio.png)

Write a script, hear the performance, then compare takes without leaving your terminal. The studio runs on Python 3.11+. Use [uv](https://docs.astral.sh/uv/) to start it from this checkout.

```sh
uv run fish-audio
```

For a standalone install, run `uv tool install .`. Use a true-color terminal with a font that includes Braille and block characters. Install mpv, ffplay or afplay for local sound. FFmpeg enables waveform and duration analysis. Playback works without it for formats supported by your player.

1. Open `fish-audio`. Enter `/login`, press Enter, then paste a [Fish Audio API key](https://fish.audio/app/api-keys) into the masked prompt. The app verifies the key and remembers it in the system keyring.
2. Type a line and press Enter. Fish Audio receives the text and generates an MP3 using [Hannah](https://fish.audio/m/9a9cf47702da476aa4629e2506d4a857) and `s3-pro-free` on first use. Other models and transcription may consume API credit. See [Fish Audio's quickstart](https://docs.fish.audio/developer-guide/getting-started/quickstart).
3. New takes play automatically. Press **Ctrl+P** to replay or stop the current recording. Files stay in `./takes` under the launch directory.

## Keep the same voice

Search with `/voices River` or `/voices --mine`. Select a result with the arrow keys and Enter, or type `/voice 1` to save the first match. The composer shows your choice. The studio sends the same [voice ID](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech) with every take, including `/again` and takes made after switching models or restarting. Timing and intonation can still vary.

The shell and studio share the selection. Run `fish-audio voice` to see it or `fish-audio voice ID` to change it. Use `fish-audio say "Hello" --voice ID` for a single take. Use `/voice default` or `fish-audio voice default` to return to Hannah.

## Compare two performances

1. Type a line and press **Enter**. Use **Ctrl+G** for a longer script. Pasting multiple lines into the prompt opens the editor with the entire text. **Ctrl+S** generates speech, and **Esc** returns to your original draft.
2. Press **Ctrl+O** to switch models without losing your draft. The list shows API IDs and credit use. Type `/again` to synthesize the previous script with the current settings. This makes a new API request.
3. Press **Ctrl+T** to browse your audio. Use the arrows to highlight a recording, press **Space** to pin it as A, move to B and press **Enter** to play both. Press **E** to edit a script recorded in this session.
4. For a quick comparison, `/compare` plays the last two takes, older first. Use `/compare 3 1` for any two entries by number. Playback and comparison reuse local files and do not need API credit.

The browser reads `take-*` audio files from `./takes`, newest filename first. Model settings and script text stay in memory. Earlier sessions show filenames. The waveform uses peaks decoded from the saved file. The playhead estimates position from elapsed time, so a remote player may start slightly later.

![Two takes in Fish Audio Studio](docs/comparison.png)

### Model names

The [Fish Audio TTS API](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech) calls the free tier `s3-pro-free`. Both the studio and `fish-audio say --model` accept these names. Existing S1 and S2 models remain available.

| Studio | Input | API model |
| --- | --- | --- |
| S3 Free (default) | `s3` or `s3-pro-free` | `s3-pro-free` |
| S3 Pro | `s3 pro` or `s3-pro` | `s3-pro` |
| Drama 3 | `drama 3` or `drama-3` | `drama-3` |

## Playback over SSH

The studio and `fish-audio say` autoplay by default. If you SSH into the host from a paired Mac, the app sends the audio back over SSH and runs macOS `afplay`. It removes the temporary recording after playback. The API key stays on the host. MP3 and WAV play directly. Opus requires ffmpeg on the host.

To pair a Mac, set `mac_host = "my-mac"` in `~/.config/fish-audio-cli/playback.toml` on the host. The SSH alias must already work without prompts and have a numeric HostName matching the Mac's incoming SSH address. When the address doesn't match, automatic playback uses the host's local audio output via mpv, ffplay or afplay. A dummy sink reports an error.

Use `/output mac` to explicitly play through the paired Mac from another session, `/output local` for host audio, or `/output auto` for automatic routing. Use `/autoplay off` to save silently and `/autoplay on` to resume.

## Whale camera

The welcome screen pans across a 3D rendering of the [Fish Audio](https://fish.audio/) waveform logo. Full-screen mode orbits the mark every 16 seconds. The default Sharp finish uses fractional Unicode blocks to keep the edges in focus. Small views use Braille dots to preserve the spaces between strokes. The camera works without an API key or GPU.

- **F2** or `/whale` opens the full-screen view. During playback the logo lights up in response to the recorded voice. **Ctrl+P** plays the latest take or stops playback. The draft stays in the studio.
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

The studio stores the voice ID and name in `voice.json` and appearance in `whale.json` under `~/.config/fish-audio-cli/` or `$XDG_CONFIG_HOME/fish-audio-cli/`. These files contain no scripts or API keys.

## Studio commands

Type `/` to browse commands. Use arrows to select, Tab to complete and Enter to run. Outside the menu, arrows recall session history. Page Up and Page Down scroll, Esc cancels or clears the prompt, and Ctrl+Q quits.

| Command | Action |
| --- | --- |
| `/voices River` or `/voices --mine` | Search up to eight results and choose with the arrow keys |
| `/voice 2` | Remember a result by number. Also accepts a voice ID or `default` |
| `/theme`, `/gradient` | Preview and save the whale's appearance |
| `/model` | Choose the speech engine |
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
fish-audio say "Welcome back." --model s3 --speed 0.95
fish-audio say - -o narration.wav --no-play < script.txt
fish-audio play narration.wav
fish-audio transcribe narration.wav > transcript.txt
```

## Development

Run `uv run pytest`, `uv run ruff check` and `uv build`. Tests use mock HTTP responses, generated PCM samples and headless terminal input. They require no account or API credit. The decode test runs when FFmpeg is installed.
