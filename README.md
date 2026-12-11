# ytascii

Play any YouTube video as **ASCII art** in your terminal, and keep the video together with
a browser-ready **HTML/JS player** on your own computer. Small, open source, MIT licensed.

## Installation

Requirements: Python 3.9+, `ffmpeg` (audio and merging video/audio streams) and
[`deno`](https://deno.com) (lets yt-dlp access all YouTube formats).

```bash
git clone https://github.com/Zenxi-art/ytascii.git && cd ytascii
python -m venv .venv
source .venv/bin/activate          # fish: source .venv/bin/activate.fish
pip install -r requirements.txt
```

System packages on Arch Linux:

```bash
yay -S ffmpeg deno
```

On Windows: `winget install ffmpeg DenoLand.Deno`, then activate the virtual environment with
`.venv\Scripts\activate`. Windows Terminal is recommended.

## Usage

**Always quote the URL** (`&` has a special meaning in shells).

```bash
python ytascii.py "https://www.youtube.com/watch?v=VIDEO_ID"              # grayscale ASCII
python ytascii.py "https://youtu.be/VIDEO_ID" --color                     # truecolor half blocks
python ytascii.py "https://youtu.be/VIDEO_ID" --color --audio             # with sound
python ytascii.py "https://youtu.be/VIDEO_ID" --color --fit stretch       # fill the whole screen
python ytascii.py "https://youtu.be/VIDEO_ID" --height 720 --color        # higher resolution
python ytascii.py "https://youtu.be/VIDEO_ID" --export-only               # only build the HTML player
python ytascii.py --list                                                  # show the local library
```

Press `Ctrl+C` to quit.

| Option | Description |
|---|---|
| `--color` | Truecolor half-block (▀) mode |
| `--audio` | Play audio with `ffplay` |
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

## How it works

1. `yt-dlp` downloads the video at low resolution (360p by default).
2. OpenCV downsizes each frame and maps brightness to the `" .:-=+*#%@"` character ramp.
3. The video plays in real time in the terminal; frames are skipped if rendering falls behind.
4. On first play, the first 10 minutes are exported at 12 FPS to the HTML/JS player.

## Troubleshooting

- **"Requested format is not available":** upgrade with `pip install -U "yt-dlp[default]"`
  and make sure `ffmpeg` and `deno` are installed.
- **`externally-managed-environment` (Arch):** install into a virtual environment, not the
  system Python (see the steps above).
- **Broken or colorless output:** use a terminal with truecolor support (kitty, alacritty,
  foot, Windows Terminal).

## Notes

- Check YouTube's Terms of Service and copyright rules before downloading videos.
  This tool is meant for personal, local use.
- For a sharper picture, use a small font and a wide terminal.

## License

MIT
