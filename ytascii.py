#!/usr/bin/env python3
"""ytascii - play any YouTube video as ASCII art in your terminal.

Every video you play is saved to a local library together with a browser player:
    ~/.local/share/ytascii/<video_id>/
        video.mp4      the original (low resolution) video
        meta.json      title, duration, URL
        index.html     ASCII player you can open in a browser
        player.js      player logic
        frames.js      pre-rendered ASCII frames
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

RAMP = np.array(list(" .:-=+*#%@"))
DATA_DIR = Path(os.environ.get("YTASCII_HOME", Path.home() / ".local/share/ytascii"))
HERE = Path(__file__).resolve().parent


class _SilentLogger:
    """Suppresses yt-dlp's own (long) error and warning output."""
    def debug(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def friendly_error(err) -> str:
    """Turns a yt-dlp error into a short, readable message."""
    raw = re.sub(r"\x1b\[[0-9;]*m", "", str(err)).strip()
    low = raw.lower()
    if "truncated" in low or "incomplete youtube id" in low:
        return ("Invalid URL: the video ID looks incomplete "
                "(YouTube IDs are 11 characters long). Make sure you copied the full link.")
    if "unsupported url" in low or "is not a valid url" in low:
        return "Invalid URL: this does not look like a YouTube video link."
    if "video unavailable" in low or "private video" in low or "has been removed" in low:
        return "Video unavailable (it may be private, removed, or blocked in your region)."
    if "sign in to confirm" in low or "confirm your age" in low:
        return "YouTube requires a sign-in or age verification for this video."
    if "requested format is not available" in low:
        return ("The requested format is not available. Try: "
                "pip install -U \"yt-dlp[default]\" and make sure ffmpeg and deno are installed.")
    if any(k in low for k in ("getaddrinfo", "urlopen error", "timed out", "unable to download webpage")):
        return "Network error: cannot reach YouTube. Check your internet connection."
    last = raw.splitlines()[-1] if raw else "unknown error"
    return "Download failed: " + re.sub(r"^ERROR:\s*", "", last)


def fetch(url: str, max_height: int) -> Path:
    """Downloads the video if needed and returns its library folder."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    h = max_height
    if shutil.which("ffmpeg"):
        fmt = (f"bv*[height<={h}][vcodec^=avc1]+ba/bv*[height<={h}]+ba/"
               f"b[height<={h}]/bv*[height<={h}]/b")
    else:
        fmt = f"b[height<={h}]/bv*[height<={h}][vcodec^=avc1]/bv*[height<={h}]/w/bv*"
    opts = {
        "format": fmt,
        "outtmpl": str(DATA_DIR / "%(id)s" / "video.%(ext)s"),
        "quiet": True,
        "logger": _SilentLogger(),
        "no_warnings": True,
        "noplaylist": True,
        "merge_output_format": "mp4",
    }
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False, process=False)
        vdir = DATA_DIR / info["id"]
        existing = [p for p in vdir.glob("video.*") if p.suffix != ".part"]
        if not existing:
            print(f"Downloading: {info.get('title')}", file=sys.stderr)
            ydl.extract_info(url, download=True)
    (vdir / "meta.json").write_text(
        json.dumps(
            {"id": info["id"], "title": info.get("title"), "duration": info.get("duration"),
             "url": info.get("webpage_url", url)},
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )
    return vdir


def video_file(vdir: Path) -> Path:
    return next(p for p in vdir.glob("video.*") if p.suffix != ".part")


def ascii_lines(frame, cols: int, rows: int):
    gray = cv2.cvtColor(cv2.resize(frame, (cols, rows), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_BGR2GRAY)
    idx = (gray.astype(np.uint16) * (len(RAMP) - 1) // 255).astype(np.uint8)
    return ["".join(r) for r in RAMP[idx]]


def color_lines(frame, cols: int, rows: int):
    """Half-block mode (▀): top pixel = foreground, bottom pixel = background (truecolor)."""
    img = cv2.resize(frame, (cols, rows * 2), interpolation=cv2.INTER_AREA)
    out = []
    for y in range(0, rows * 2, 2):
        top, bot = img[y], img[y + 1]
        parts = [
            f"\x1b[38;2;{t[2]};{t[1]};{t[0]};48;2;{b[2]};{b[1]};{b[0]}m▀"
            for t, b in zip(top.tolist(), bot.tolist())
        ]
        out.append("".join(parts) + "\x1b[0m")
    return out


def fit(cap_w: int, cap_h: int, cols_opt, mode: str):
    """Computes the output size in terminal cells.

    mode:
      cover   - fill the whole terminal, cropping the overflow from the center (default)
      stretch - fill the whole terminal, stretching the image (no crop, distorted)
      contain - keep the aspect ratio, leaving empty borders if needed
    A terminal cell is about 1:2, so one row counts as two pixels of height.
    """
    term = shutil.get_terminal_size((100, 30))
    cols = cols_opt or term.columns
    rows = term.lines
    if mode == "contain":
        r = int(cols * cap_h / cap_w / 2)
        if r > rows:
            cols = int(rows * 2 * cap_w / cap_h)
        else:
            rows = r
    return max(cols, 10), max(rows, 4)


def crop_to(frame, aspect: float):
    """Center-crops a frame to the given width/height aspect ratio."""
    h, w = frame.shape[:2]
    if w / h > aspect:
        nw = int(h * aspect)
        x = (w - nw) // 2
        return frame[:, x:x + nw]
    nh = int(w / aspect)
    y = (h - nh) // 2
    return frame[y:y + nh]


def play(path: Path, color: bool, cols_opt, audio: bool, mode: str = "cover"):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    render = color_lines if color else ascii_lines
    last_dims = None

    proc = None
    if audio and shutil.which("ffplay"):
        proc = subprocess.Popen(
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)],
            stdin=subprocess.DEVNULL,
        )
    elif audio:
        print("ffplay not found, audio disabled.", file=sys.stderr)

    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J")
    try:
        start = time.perf_counter()
        pos = -1
        while True:
            target = int((time.perf_counter() - start) * fps)
            if target <= pos:
                time.sleep(max(0.0, (pos + 1) / fps - (time.perf_counter() - start)))
                continue
            while pos + 1 < target:
                if not cap.grab():
                    return
                pos += 1
            ok, frame = cap.read()
            if not ok:
                return
            pos += 1
            cols, rows = fit(w, h, cols_opt, mode)
            clear = ""
            if (cols, rows) != last_dims:
                clear = "\x1b[2J"
                last_dims = (cols, rows)
            if mode == "cover":
                frame = crop_to(frame, cols / (rows * 2))
            sys.stdout.write("\x1b[H" + clear + "\n".join(render(frame, cols, rows)))
            sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        cap.release()
        if proc:
            proc.terminate()


def export_html(vdir: Path, cols: int = 100, fps_out: float = 12.0, max_seconds: int = 600):
    cap = cv2.VideoCapture(str(video_file(vdir)))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    rows = max(int(cols * h / w * 0.5), 4)
    step = max(fps / fps_out, 1.0)
    frames, i, nxt = [], 0, 0.0
    limit = int(max_seconds * fps)
    while i < limit:
        ok = cap.grab()
        if not ok:
            break
        if i >= nxt:
            ok, frame = cap.retrieve()
            if ok:
                frames.append("\n".join(ascii_lines(frame, cols, rows)))
            nxt += step
        i += 1
    cap.release()
    meta = json.loads((vdir / "meta.json").read_text(encoding="utf-8"))
    (vdir / "frames.js").write_text(
        "window.FPS=%s;window.FRAMES=%s;" % (fps_out, json.dumps(frames)), encoding="utf-8")
    shutil.copy(HERE / "web" / "player.js", vdir / "player.js")
    html = (HERE / "web" / "index.html").read_text(encoding="utf-8")
    html = html.replace("{{TITLE}}", meta.get("title") or meta["id"]).replace(
        "{{VIDEO}}", video_file(vdir).name)
    (vdir / "index.html").write_text(html, encoding="utf-8")
    return vdir / "index.html"


def list_library():
    if not DATA_DIR.exists():
        print("Library is empty.")
        return
    for d in sorted(DATA_DIR.iterdir()):
        m = d / "meta.json"
        if m.exists():
            meta = json.loads(m.read_text(encoding="utf-8"))
            print(f"{meta['id']}  {meta.get('title')}  ->  {d}")


def main():
    ap = argparse.ArgumentParser(description="Play any YouTube video as ASCII art in your terminal.")
    ap.add_argument("url", nargs="?", help="YouTube URL")
    ap.add_argument("--color", action="store_true", help="truecolor half-block mode")
    ap.add_argument("--audio", action="store_true", help="play audio with ffplay")
    ap.add_argument("--cols", type=int, help="width in columns (default: terminal width)")
    ap.add_argument("--fit", choices=["cover", "stretch", "contain"], default="cover",
                    help="cover: fill the screen and crop (default), stretch: distort to fill, "
                         "contain: keep aspect ratio")
    ap.add_argument("--height", type=int, default=360, help="maximum download resolution")
    ap.add_argument("--no-html", action="store_true", help="skip the HTML/JS export")
    ap.add_argument("--export-only", action="store_true", help="do not play, only generate the HTML player")
    ap.add_argument("--list", action="store_true", help="list the local library")
    ap.add_argument("--debug", action="store_true", help="show the full traceback on errors")
    a = ap.parse_args()

    if a.list:
        return list_library()
    if not a.url:
        ap.error("please provide a YouTube URL")

    try:
        vdir = fetch(a.url, a.height)
    except DownloadError as e:
        if a.debug:
            raise
        sys.exit(f"Error: {friendly_error(e)}")
    if not a.no_html and not (vdir / "index.html").exists():
        print("Preparing HTML/JS player...", file=sys.stderr)
        export_html(vdir)
    if a.export_only:
        print(vdir / "index.html")
        return
    play(video_file(vdir), a.color, a.cols, a.audio, a.fit)
    print(f"Local copy: {vdir}")


if __name__ == "__main__":
    main()
