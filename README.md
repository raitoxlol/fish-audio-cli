# Fish Audio Studio

![Fish Audio Studio with its 3D whale and speech prompt](docs/studio.png)

A terminal workspace for writing and auditioning speech. Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). Run `uv run fish-audio` from this checkout. For a standalone install, use `uv tool install .`.

1. Open `fish-audio`. Enter `/login`, press Enter, then paste a [Fish Audio API key](https://fish.audio/app/api-keys) into the masked prompt. The app verifies the key and remembers it in the system keyring.
2. Type a line and press Enter. Fish Audio receives the text and generates an MP3 using the default voice and `s3-pro-free`. Other models and transcription may consume API credit. See [Fish Audio's quickstart](https://docs.fish.audio/developer-guide/getting-started/quickstart).
3. New takes play automatically. Press Ctrl+P to replay. Files stay in `./takes` under the launch directory.

## Playback over SSH

The studio and `fish-audio say` autoplay by default. If you SSH into the host from a paired Mac, the app sends the audio back over SSH and runs macOS `afplay`. It removes the temporary recording after playback. The API key stays on the host. MP3 and WAV play directly. Opus requires ffmpeg on the host.

To pair a Mac, set `mac_host = "my-mac"` in `~/.config/fish-audio-cli/playback.toml` on the host. The SSH alias must already work without prompts and have a numeric HostName matching the Mac's incoming SSH address. When the address doesn't match, automatic playback uses the host's local audio output via mpv, ffplay or afplay. A dummy sink reports an error.

Use `/output mac` to explicitly play through the paired Mac from another session, `/output local` for host audio, or `/output auto` for automatic routing. Use `/autoplay off` to save silently and `/autoplay on` to resume.

## Whale camera

The welcome screen pans across a 3D rendering of the [Fish Audio](https://fish.audio/) waveform logo. Full-screen mode orbits the mark every 16 seconds. Both views render locally using Unicode half blocks. Use a true-color terminal for the gradients. The camera works without an API key or GPU.

- **F2** or `/whale` opens the full-screen view. The draft stays in the studio.
- **← / →** orbit the whale. **↑ / ↓** tilt the camera. **Space** pauses or resumes motion. You can still steer while paused.
- **Esc** or **F2** returns to the studio. Pause first to keep your chosen angle. **F3** pauses or resumes motion from the welcome screen.

## Studio commands

Type `/` to browse commands. Use arrows to select, Tab to complete and Enter to run. Outside the menu, arrows recall session history. Page Up and Page Down scroll, Esc cancels or clears the prompt, and Ctrl+Q quits.

| Command | Action |
| --- | --- |
| `/voices River` or `/voices --mine` | Search up to eight results and choose with the arrow keys |
| `/voice 2` | Select a result by number. Also accepts a model ID or `default` |
| `/model` | Choose the speech engine |
| `/speed 1.15` | Set speaking rate from 0.5 to 2 |
| `/format wav` | Choose MP3, WAV or Opus |
| `/takes`, `/play 2` | List the latest 20 takes or play one by recency |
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
fish-audio say "Welcome back." --speed 0.95
fish-audio say - -o narration.wav --no-play < script.txt
fish-audio play narration.wav
fish-audio transcribe narration.wav > transcript.txt
```

## Development

Run `uv run pytest`, `uv run ruff check` and `uv build`. Tests use mock HTTP responses and headless terminal input. They require no account or API credit.
