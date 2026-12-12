# yt-ascii

[![CI](https://github.com/Zenxi-art/ytascii/actions/workflows/ci.yml/badge.svg)](https://github.com/Zenxi-art/ytascii/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/yt-ascii)](https://pypi.org/project/yt-ascii/)
[![Python](https://img.shields.io/pypi/pyversions/yt-ascii)](https://pypi.org/project/yt-ascii/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/Zenxi-art/ytascii/blob/main/LICENSE)

Play any YouTube video as **ASCII art** in your terminal. Type `yt-ascii`, paste a link, and it plays.
The video and a browser-ready **HTML/JS player** are also kept on your own computer.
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
yt-ascii "https://www.youtube.com/watch?v=VIDEO_ID"     # plays right away
yt-ascii                                                 # prompts you to paste a link
```

Pasting at the prompt means you never have to worry about quoting links that contain `&`.
When passing a link as an argument, **quote it**.

### Keys

| Key | Action |
|---|---|
| `q` | quit (also Esc / Ctrl-C) |
| `m` | cycle render mode (pixels, ascii, mono) |
| `+` `-` | brightness |
| `s` | show / hide the status bar |

Resizing the terminal re-fits the picture automatically.

### Options

| Option | Description |
|---|---|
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
2. OpenCV downsizes each frame and renders it as half blocks, coloured characters or plain
   characters from the `" .:-=+*#%@"` brightness ramp.
3. The video plays in real time in the terminal; frames are skipped if rendering falls behind.
4. On first play, the first 10 minutes are exported at 12 FPS to the HTML/JS player.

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
