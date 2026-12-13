# yt-ascii

[![CI](https://github.com/Zenxi-art/ytascii/actions/workflows/ci.yml/badge.svg)](https://github.com/Zenxi-art/ytascii/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/yt-ascii)](https://pypi.org/project/yt-ascii/)
[![Python](https://img.shields.io/pypi/pyversions/yt-ascii)](https://pypi.org/project/yt-ascii/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/Zenxi-art/ytascii/blob/main/LICENSE)

Play any YouTube video as **ASCII art** in your terminal. Type `yt-ascii`, then paste a link or just
type what you want to watch: results are numbered, pick one and it plays. Pause, seek, switch render
modes and more with single keys. The video and a browser-ready **HTML/JS player** are also kept on
your own computer.
Small, open source, MIT licensed.

![The three render modes: pixels, ascii and mono, with the status bar](https://raw.githubusercontent.com/Zenxi-art/ytascii/main/docs/demo.gif)

*The three render modes (`pixels`, `ascii`, `mono`) and the status bar. This clip was rendered
from a generated test animation by yt-ascii's own renderers.*

## Installation

Requirements: Python 3.9+, `ffmpeg` (sound and merging video/audio streams) and
[`deno`](https://deno.com) (lets yt-dlp access all YouTube formats).

Recommended: install it as a command with [`pipx`](https://pipx.pypa.io).

```bash
yay -S python-pipx ffmpeg deno        # Arch Linux
pipx ensurepath                        # then restart your terminal
pipx install yt-ascii                  # from PyPI
```

Latest development version straight from GitHub:

```bash
pipx install git+https://github.com/Zenxi-art/ytascii.git
```

Update later with `pipx upgrade yt-ascii`. On Windows: `winget install ffmpeg DenoLand.Deno`
and `pip install pipx`.

## Usage

```bash
yt-ascii                                                 # welcome screen and a prompt
yt-ascii lofi study music                                # search, then pick a result
yt-ascii "https://www.youtube.com/watch?v=VIDEO_ID"      # plays right away
```

Running `yt-ascii` with no arguments shows a welcome screen and a prompt. Paste a link to play it, or
type a search (example output, your results will differ):

```
Paste a YouTube link or type a search (Enter to quit): lofi study music
Searching for: lofi study music

  1.  2:00:01  lofi study music mix  ·  Example Channel
  2.    58:12  chill beats to study to  ·  Another Channel
  3.     3:24  lofi study music (loop)  ·  Third Channel

Pick 1-3, type a new search, or press Enter to go back: 1
```

Type the number to play that result. Typing words instead starts a new search, and pressing Enter goes
back. When the video ends (or you press `q`) you are returned to the prompt, so you can keep watching.
`--results N` changes how many results are listed.

Pasting at the prompt means you never have to worry about quoting links that contain `&`.
When passing a link as an argument, **quote it**.

### Keys

| Key | Action |
|---|---|
| `q` | quit (also Esc / Ctrl-C) |
| `space` | pause / resume |
| `←` `→` | seek back / forward 5 seconds |
| `m` | cycle render mode (pixels, ascii, mono) |
| `+` `-` | brightness |
| `s` | show / hide the status bar |

Resizing the terminal re-fits the picture automatically. Holding an arrow key keeps seeking. Seeking
and resuming restart the audio at the new position, so the sound may lag by a fraction of a second.

### Options

| Option | Description |
|---|---|
| `--results N` | How many search results to list (default 5) |
| `--mode {pixels,ascii,mono}` | `pixels`: truecolor half blocks (default). `ascii`: coloured characters. `mono`: plain characters |
| `--brightness N` | Initial brightness gain (default 1.0) |
| `--no-audio` | Play without sound (sound is on by default when `ffplay` is installed) |
| `--fit cover\|stretch\|contain` | `cover`: fill the screen, crop the overflow (default). `stretch`: distort to fill. `contain`: keep aspect ratio |
| `--cols N` | Fix the width (default: terminal width) |
| `--height N` | Maximum download resolution (default 360) |
| `--no-html` | Skip the HTML/JS export |
| `--export-only` | Do not play, only generate the HTML player |
| `--list` | List the local library |
| `--debug` | Show the full traceback on errors |

Common problems such as an invalid URL produce a short message and exit code `1`.

## Local library

Each video is saved to the following folder (override with `YTASCII_HOME`):

```
~/.local/share/ytascii/<video_id>/
├── video.mp4     low-resolution copy of the video
├── meta.json     title, duration, URL
├── frames.js     pre-rendered ASCII frames
├── player.js     player logic
└── index.html    open in a browser; ASCII frames play in sync with the video
```

You can open `index.html` directly in a browser, no server needed.

## Development

```bash
git clone https://github.com/Zenxi-art/ytascii.git && cd ytascii
python -m venv .venv
source .venv/bin/activate          # fish: source .venv/bin/activate.fish
pip install -e ".[dev]"
python -m pytest                   # run the tests
yt-ascii "https://youtu.be/VIDEO_ID"
```

See [CONTRIBUTING.md](https://github.com/Zenxi-art/ytascii/blob/main/CONTRIBUTING.md) for the release process.

## How it works

1. `yt-dlp` downloads the video at low resolution (360p by default).
2. Searches use yt-dlp's `ytsearch`, so no API key is needed.
3. OpenCV downsizes each frame and renders it as half blocks, coloured characters or plain
   characters from the `" .:-=+*#%@"` brightness ramp.
4. The video plays in real time in the terminal; frames are skipped if rendering falls behind.
5. On first play, the first 10 minutes are exported at 12 FPS to the HTML/JS player.

## Troubleshooting

- **"Requested format is not available":** upgrade yt-dlp (`pipx upgrade yt-ascii` or
  `pip install -U "yt-dlp[default]"`) and make sure `ffmpeg` and `deno` are installed.
- **`externally-managed-environment` (Arch):** use `pipx` or a virtual environment, not the
  system Python.
- **No sound:** install `ffmpeg` (it provides `ffplay`).
- **Broken or colorless output:** use a terminal with truecolor support (kitty, alacritty,
  foot, Windows Terminal).

## Notes

- Check YouTube's Terms of Service and copyright rules before downloading videos.
  This tool is meant for personal, local use.
- For a sharper picture, use a small font and a wide terminal.

## License

MIT
