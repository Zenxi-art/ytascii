#!/usr/bin/env python3
"""yt-ascii - play any YouTube video as ASCII art in your terminal.

Run `yt-ascii` with no arguments to get a prompt where you can paste a YouTube link or type
what you want to watch. Search results are numbered; pick one and it plays.

Every video you play is saved to a local library together with a browser player:
    ~/.local/share/ytascii/<video_id>/
        video.mp4      the original (low resolution) video
        meta.json      title, duration, URL
        index.html     ASCII player you can open in a browser
        player.js      player logic
        frames.js      pre-rendered ASCII frames

Keys while playing:
    q / Esc / Ctrl-C   quit
    space              pause / resume
    left / right       seek back / forward 5 seconds
    m                  cycle render mode (pixels, ascii, mono)
    + / -              brightness
    s                  show / hide the status bar
"""
import argparse
import html
import json
import os
import re
import select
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
MODES = ["pixels", "ascii", "mono"]
SEEK_SECONDS = 5.0
DATA_DIR = Path(os.environ.get("YTASCII_HOME", Path.home() / ".local/share/ytascii"))

BANNER = """\
██╗    ██╗███████╗██╗      ██████╗ ██████╗ ███╗   ███╗███████╗
██║    ██║██╔════╝██║     ██╔════╝██╔═══██╗████╗ ████║██╔════╝
██║ █╗ ██║█████╗  ██║     ██║     ██║   ██║██╔████╔██║█████╗
██║███╗██║██╔══╝  ██║     ██║     ██║   ██║██║╚██╔╝██║██╔══╝
╚███╔███╔╝███████╗███████╗╚██████╗╚██████╔╝██║ ╚═╝ ██║███████╗
 ╚══╝╚══╝ ╚══════╝╚══════╝ ╚═════╝ ╚═════╝ ╚═╝     ╚═╝╚══════╝

████████╗ ██████╗
╚══██╔══╝██╔═══██╗
   ██║   ██║   ██║
   ██║   ██║   ██║
   ██║   ╚██████╔╝
   ╚═╝    ╚═════╝

██╗   ██╗████████╗       █████╗ ███████╗ ██████╗██╗██╗
╚██╗ ██╔╝╚══██╔══╝      ██╔══██╗██╔════╝██╔════╝██║██║
 ╚████╔╝    ██║   █████╗███████║███████╗██║     ██║██║
  ╚██╔╝     ██║   ╚════╝██╔══██║╚════██║██║     ██║██║
   ██║      ██║         ██║  ██║███████║╚██████╗██║██║
   ╚═╝      ╚═╝         ╚═╝  ╚═╝╚══════╝ ╚═════╝╚═╝╚═╝
"""

PLAYER_JS = """(function () {
  var pre = document.getElementById("screen");
  var video = document.getElementById("v");
  var last = -1;

  function tick() {
    var i = Math.min(Math.floor(video.currentTime * window.FPS), window.FRAMES.length - 1);
    if (i !== last && i >= 0) {
      pre.textContent = window.FRAMES[i];
      last = i;
    }
    requestAnimationFrame(tick);
  }

  pre.textContent = window.FRAMES[0] || "";
  requestAnimationFrame(tick);
})();
"""

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{TITLE}} - yt-ascii</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; background: #0b0b0b; color: #d8d8d8; font-family: system-ui, sans-serif;
         display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 16px; }
  h1 { font-size: 1rem; font-weight: 500; margin: 0; }
  #screen { margin: 0; font: 8px/8px ui-monospace, "DejaVu Sans Mono", monospace;
            color: #e6e6e6; white-space: pre; letter-spacing: 0; }
  video { width: min(100%, 640px); border-radius: 6px; }
</style>
</head>
<body>
  <h1>{{TITLE}}</h1>
  <pre id="screen"></pre>
  <video id="v" src="{{VIDEO}}" controls></video>
  <script src="frames.js"></script>
  <script src="player.js"></script>
</body>
</html>
"""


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
    if any(k in low for k in ("getaddrinfo", "urlopen error", "timed out", "unable to download webpage",
                              "unable to download api page", "unable to connect",
                              "name resolution", "connection reset", "network is unreachable")):
        return "Network error: cannot reach YouTube. Check your internet connection."
    last = raw.splitlines()[-1] if raw else "unknown error"
    last = re.sub(r"^ERROR:\s*", "", last.split("; please report this issue")[0]).strip()
    return "Download failed: " + (last[:197] + "..." if len(last) > 200 else last)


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


def looks_like_url(text: str) -> bool:
    t = text.strip().lower()
    if not t or any(c.isspace() for c in t):
        return False
    return t.startswith(("http://", "https://", "www.")) or "youtube.com/" in t or "youtu.be/" in t


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def search_videos(query: str, count: int = 5):
    """Searches YouTube and returns a list of {id, title, channel, duration, url} dicts."""
    opts = {
        "quiet": True,
        "logger": _SilentLogger(),
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{count}:{query}", download=False)
    results = []
    for e in (info or {}).get("entries") or []:
        if not e or not e.get("id"):
            continue
        results.append({
            "id": e["id"],
            "title": e.get("title") or e["id"],
            "channel": e.get("channel") or e.get("uploader") or "",
            "duration": e.get("duration"),
            "url": watch_url(e["id"]),
        })
    return results


def format_duration(seconds) -> str:
    if not seconds:
        return "--:--"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def print_results(results):
    width = shutil.get_terminal_size((100, 30)).columns
    print()
    for i, r in enumerate(results, 1):
        line = f"  {i}. {format_duration(r['duration']):>8}  {r['title']}"
        if r["channel"]:
            line += f"  ·  {r['channel']}"
        print(line[:width - 1])
    print()


def resolve(text: str, count: int = 5, ask=input):
    """Turns what the user typed into a video URL. Returns None if they went back."""
    while True:
        if looks_like_url(text):
            return text
        print(f"Searching for: {text}")
        results = search_videos(text, count)
        if not results:
            print("No results. Try different words.")
            return None
        print_results(results)
        while True:
            pick = ask(f"Pick 1-{len(results)}, type a new search, or press Enter to go back: ")
            pick = pick.strip().strip("'\"")
            if not pick:
                return None
            if pick.isdigit():
                n = int(pick)
                if 1 <= n <= len(results):
                    return results[n - 1]["url"]
                print(f"There is no number {n} in the list.")
                continue
            text = pick
            break


def print_banner():
    term = shutil.get_terminal_size((100, 30))
    lines = BANNER.splitlines()
    width = max(len(line) for line in lines)
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    if term.columns >= width and term.lines >= len(lines) + 8:
        for i, line in enumerate(lines):
            if color and line.strip():
                k = i / max(len(lines) - 1, 1)
                r, g, b = int(80 + 140 * k), int(200 - 110 * k), 255
                print(f"\x1b[38;2;{r};{g};{b}m{line}\x1b[0m")
            else:
                print(line)
    else:
        print("yt-ascii")
    print()
    print("Play any YouTube video as ASCII art in your terminal.")
    print("While playing: space pause   ←/→ seek 5s   m mode   +/- brightness   s status bar   q quit")


def play_url(url: str, a) -> None:
    """Downloads (if needed) and plays one video. Raises DownloadError on failure."""
    vdir = fetch(url, a.height)
    if not a.no_html and not (vdir / "index.html").exists():
        print("Preparing HTML/JS player...", file=sys.stderr)
        export_html(vdir)
    if a.export_only:
        print(vdir / "index.html")
        return
    meta = json.loads((vdir / "meta.json").read_text(encoding="utf-8"))
    play(video_file(vdir), a.mode, a.cols, not a.no_audio, a.fit, a.brightness,
         meta.get("title") or meta["id"], meta.get("duration"))
    print(f"Local copy: {vdir}")


def run_session(a, ask=input) -> None:
    """Interactive mode: banner, then a prompt that takes a link or a search, over and over."""
    try:
        import readline  # noqa: F401  (line editing for input())
    except ImportError:
        pass
    print_banner()
    while True:
        print()
        try:
            text = ask("Paste a YouTube link or type a search (Enter to quit): ")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        text = text.strip().strip("'\"")
        if not text:
            return
        try:
            url = resolve(text, a.results, ask)
            if url:
                play_url(url, a)
        except DownloadError as e:
            print(f"Error: {friendly_error(e)}")
        except (EOFError, KeyboardInterrupt):
            print()


def mono_lines(frame, cols: int, rows: int):
    gray = cv2.cvtColor(cv2.resize(frame, (cols, rows), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_BGR2GRAY)
    idx = (gray.astype(np.uint16) * (len(RAMP) - 1) // 255).astype(np.uint8)
    return ["".join(r) for r in RAMP[idx]]


def ascii_lines(frame, cols: int, rows: int):
    """Coloured characters: the character encodes brightness, the colour comes from the pixel."""
    img = cv2.resize(frame, (cols, rows), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    idx = (gray.astype(np.uint16) * (len(RAMP) - 1) // 255).astype(np.uint8)
    out = []
    for y in range(rows):
        chars = RAMP[idx[y]]
        parts = [f"\x1b[38;2;{p[2]};{p[1]};{p[0]}m{c}" for p, c in zip(img[y].tolist(), chars)]
        out.append("".join(parts) + "\x1b[0m")
    return out


def pixel_lines(frame, cols: int, rows: int):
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


RENDERERS = {"pixels": pixel_lines, "ascii": ascii_lines, "mono": mono_lines}


def fit(cap_w: int, cap_h: int, cols_opt, mode: str, reserve: int = 0):
    """Computes the output size in terminal cells.

    mode:
      cover   - fill the whole terminal, cropping the overflow from the center (default)
      stretch - fill the whole terminal, stretching the image (no crop, distorted)
      contain - keep the aspect ratio, leaving empty borders if needed
    reserve is the number of rows kept free at the bottom (for the status bar).
    A terminal cell is about 1:2, so one row counts as two pixels of height.
    """
    term = shutil.get_terminal_size((100, 30))
    cols = cols_opt or term.columns
    rows = term.lines - reserve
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


ARROWS = {"A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT"}
WINDOWS_ARROWS = {"H": "UP", "P": "DOWN", "M": "RIGHT", "K": "LEFT"}


def parse_keys(data: bytes):
    """Turns raw terminal input into key names: characters, 'LEFT', 'RIGHT', 'UP', 'DOWN'."""
    keys, i, n = [], 0, len(data)
    while i < n:
        b = data[i]
        if b == 0x1b:
            if i + 1 < n and data[i + 1] in b"[O":
                j = i + 2
                while j < n and not 0x40 <= data[j] <= 0x7e:
                    j += 1
                if j >= n:
                    break
                name = ARROWS.get(chr(data[j]))
                if name:
                    keys.append(name)
                i = j + 1
                continue
            keys.append("\x1b")
        elif b < 0x80:
            keys.append(chr(b))
        i += 1
    return keys


class Keys:
    """Non-blocking key input (Unix and Windows). Does nothing if stdin is not a terminal."""

    def __init__(self):
        self.active = sys.stdin.isatty()
        self.old = None

    def __enter__(self):
        if self.active and os.name != "nt":
            import termios
            import tty
            self.fd = sys.stdin.fileno()
            self.old = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        return self

    def __exit__(self, *exc):
        if self.old is not None:
            import termios
            termios.tcflush(self.fd, termios.TCIFLUSH)
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def poll(self):
        if not self.active:
            return []
        if os.name == "nt":
            import msvcrt
            keys = []
            while msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    name = WINDOWS_ARROWS.get(msvcrt.getwch())
                    if name:
                        keys.append(name)
                    continue
                keys.append(ch)
            return keys
        keys = []
        while select.select([sys.stdin], [], [], 0)[0]:
            data = os.read(self.fd, 64)
            if not data:
                break
            keys.extend(parse_keys(data))
        return keys


class Clock:
    """Media clock that can be paused and moved."""

    def __init__(self):
        self.base = 0.0
        self.wall = time.perf_counter()
        self.paused = False

    def now(self) -> float:
        if self.paused:
            return self.base
        return self.base + time.perf_counter() - self.wall

    def pause(self):
        if not self.paused:
            self.base = self.now()
            self.paused = True

    def resume(self):
        if self.paused:
            self.wall = time.perf_counter()
            self.paused = False

    def seek(self, t: float):
        self.base = t
        self.wall = time.perf_counter()


class Audio:
    """Plays the audio with ffplay. ffplay cannot seek while running, so it is restarted at a position."""

    def __init__(self, path: Path, enabled: bool):
        self.path = path
        self.exe = shutil.which("ffplay") if enabled else None
        self.proc = None

    def start(self, at: float = 0.0):
        self.stop()
        if self.exe:
            self.proc = subprocess.Popen(
                [self.exe, "-nodisp", "-autoexit", "-loglevel", "quiet",
                 "-ss", f"{max(at, 0.0):.2f}", str(self.path)],
                stdin=subprocess.DEVNULL,
            )

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None


HINTS_FULL = "q quit  space pause  ←→ seek  m mode  +/- bright  s bar"
HINTS_SHORT = "q  space  ←→  m  +/-  s"
MIN_TITLE = 14


def status_bar(width: int, title: str, mode: str, gain: float, elapsed: float, duration,
               paused: bool = False):
    def clock(s):
        s = int(s)
        return f"{s // 60:02d}:{s % 60:02d}"
    t = clock(elapsed) + (f" / {clock(duration)}" if duration else "")
    if paused:
        t = "paused " + t
    head = f" | {mode} | bright {int(round(gain * 100))}% | {t} | "
    for hints in (HINTS_FULL, HINTS_SHORT):
        tail = head + hints + " "
        if width - len(tail) - 1 >= MIN_TITLE:
            break
    room = max(width - len(tail) - 1, 0)
    if len(title) > room:
        title = title[:max(room - 1, 0)] + "…" if room > 1 else ""
    return (" " + title + tail)[:width].ljust(width)


def play(path: Path, render_mode: str = "pixels", cols_opt=None, audio: bool = True,
         fit_mode: str = "cover", gain: float = 1.0, title: str = "", duration=None,
         show_bar: bool = False):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if not duration and total > 0:
        duration = total / fps

    snd = Audio(path, audio)
    if audio and not snd.exe:
        print("ffplay not found, playing without sound.", file=sys.stderr)

    clock = Clock()
    frame = None
    pos = -1
    need_read = False
    redraw = False
    last_state = None

    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J")
    try:
        with Keys() as keys:
            snd.start(0.0)
            clock = Clock()
            while True:
                seek_to = None
                for k in keys.poll():
                    if k in ("q", "Q", "\x1b", "\x03"):
                        return
                    if k == " ":
                        if clock.paused:
                            clock.resume()
                            snd.start(clock.now())
                        else:
                            clock.pause()
                            snd.stop()
                    elif k in ("LEFT", "RIGHT"):
                        cur = clock.now() if seek_to is None else seek_to
                        seek_to = cur + (SEEK_SECONDS if k == "RIGHT" else -SEEK_SECONDS)
                    elif k in ("m", "M"):
                        render_mode = MODES[(MODES.index(render_mode) + 1) % len(MODES)]
                    elif k in ("+", "="):
                        gain = min(gain * 1.1, 3.0)
                    elif k in ("-", "_"):
                        gain = max(gain / 1.1, 0.3)
                    elif k in ("s", "S"):
                        show_bar = not show_bar
                    redraw = True

                if seek_to is not None:
                    top = max(duration - 1.0 / fps, 0.0) if duration else float("inf")
                    t = min(max(seek_to, 0.0), top)
                    idx = int(t * fps)
                    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    pos = idx - 1
                    clock.seek(t)
                    if not clock.paused:
                        snd.start(t)
                    need_read = clock.paused

                term = shutil.get_terminal_size((100, 30))
                cols, rows = fit(w, h, cols_opt, fit_mode, 1 if show_bar else 0)
                state = (cols, rows, show_bar, term.columns, term.lines)

                if clock.paused:
                    if need_read or frame is None:
                        ok, f = cap.read()
                        if ok:
                            frame = f
                            pos += 1
                        need_read = False
                    elif not redraw and state == last_state:
                        time.sleep(0.03)
                        continue
                    if frame is None:
                        time.sleep(0.03)
                        continue
                else:
                    target = int(clock.now() * fps)
                    if target <= pos:
                        time.sleep(max(0.0, min(0.02, (pos + 1) / fps - clock.now())))
                        continue
                    while pos + 1 < target:
                        if not cap.grab():
                            return
                        pos += 1
                    ok, frame = cap.read()
                    if not ok:
                        return
                    pos += 1

                img = cv2.convertScaleAbs(frame, alpha=gain) if gain != 1.0 else frame
                if fit_mode == "cover":
                    img = crop_to(img, cols / (rows * 2))
                clear = "\x1b[2J" if state != last_state else ""
                out = "\x1b[H" + clear + "\n".join(RENDERERS[render_mode](img, cols, rows))
                if show_bar:
                    shown = min(clock.now(), duration) if duration else clock.now()
                    bar = status_bar(term.columns, title, render_mode, gain, shown, duration,
                                     clock.paused)
                    out += f"\x1b[{term.lines};1H\x1b[7m{bar}\x1b[0m"
                sys.stdout.write(out)
                sys.stdout.flush()
                last_state = state
                redraw = False
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        cap.release()
        snd.stop()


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
                frames.append("\n".join(mono_lines(frame, cols, rows)))
            nxt += step
        i += 1
    cap.release()
    meta = json.loads((vdir / "meta.json").read_text(encoding="utf-8"))
    (vdir / "frames.js").write_text(
        "window.FPS=%s;window.FRAMES=%s;" % (fps_out, json.dumps(frames)), encoding="utf-8")
    (vdir / "player.js").write_text(PLAYER_JS, encoding="utf-8")
    page = INDEX_HTML.replace("{{TITLE}}", html.escape(meta.get("title") or meta["id"])).replace(
        "{{VIDEO}}", html.escape(video_file(vdir).name))
    (vdir / "index.html").write_text(page, encoding="utf-8")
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
    ap = argparse.ArgumentParser(
        prog="yt-ascii",
        description="Play any YouTube video as ASCII art in your terminal. Run it with no "
                    "arguments for a prompt that takes a link or a search. "
                    "Keys: space pause, left/right seek, m render mode, +/- brightness, "
                    "s status bar, q quit.")
    ap.add_argument("query", nargs="*", metavar="url_or_search",
                    help="a YouTube link, or words to search for (omit it to get a prompt)")
    ap.add_argument("--results", type=int, default=5, metavar="N",
                    help="how many search results to list (default 5)")
    ap.add_argument("--mode", choices=MODES, default="pixels",
                    help="pixels: truecolor half blocks (default), ascii: coloured characters, "
                         "mono: plain characters")
    ap.add_argument("--brightness", type=float, default=1.0, help="initial brightness gain (default 1.0)")
    ap.add_argument("--no-audio", action="store_true", help="play without sound")
    ap.add_argument("--cols", type=int, help="width in columns (default: terminal width)")
    ap.add_argument("--fit", choices=["cover", "stretch", "contain"], default="cover",
                    help="cover: fill the screen and crop (default), stretch: distort to fill, "
                         "contain: keep aspect ratio")
    ap.add_argument("--height", type=int, default=360, help="maximum download resolution")
    ap.add_argument("--no-html", action="store_true", help="skip the HTML/JS export")
    ap.add_argument("--export-only", action="store_true", help="do not play, only generate the HTML player")
    ap.add_argument("--list", action="store_true", help="list the local library")
    ap.add_argument("--debug", action="store_true", help="show the full traceback on errors")
    ap.add_argument("--color", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--audio", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()

    if a.list:
        return list_library()

    text = " ".join(a.query).strip().strip("'\"")
    try:
        if not text:
            if sys.stdin.isatty():
                return run_session(a)
            ap.error("please provide a YouTube URL or search words")
        if looks_like_url(text):
            url = text
        else:
            if not sys.stdin.isatty():
                sys.exit("Error: searching needs an interactive terminal. Pass a YouTube link instead.")
            url = resolve(text, a.results)
            if not url:
                return
        play_url(url, a)
    except DownloadError as e:
        if a.debug:
            raise
        sys.exit(f"Error: {friendly_error(e)}")
    except (EOFError, KeyboardInterrupt):
        print()


if __name__ == "__main__":
    main()
