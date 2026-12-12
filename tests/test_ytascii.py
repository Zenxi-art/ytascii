import json
import os
import sys

import cv2
import numpy as np
import pytest

import ytascii as y


@pytest.fixture
def frame():
    f = np.zeros((90, 160, 3), np.uint8)
    f[:, 80:] = 255
    return f


@pytest.fixture
def term(monkeypatch):
    def set_size(cols, lines):
        monkeypatch.setattr(y.shutil, "get_terminal_size",
                            lambda default=None: os.terminal_size((cols, lines)))
    return set_size


class TestFit:
    def test_cover_and_stretch_fill_terminal(self, term):
        term(190, 50)
        assert y.fit(160, 90, None, "cover") == (190, 50)
        assert y.fit(160, 90, None, "stretch") == (190, 50)

    def test_contain_keeps_aspect_ratio(self, term):
        term(190, 50)
        cols, rows = y.fit(160, 90, None, "contain")
        assert rows == 50
        assert abs(cols / (rows * 2) - 160 / 90) < 0.05

    def test_reserve_rows_for_status_bar(self, term):
        term(100, 30)
        assert y.fit(160, 90, None, "cover", reserve=1) == (100, 29)

    def test_cols_override(self, term):
        term(100, 30)
        assert y.fit(160, 90, 60, "stretch")[0] == 60

    def test_minimum_size(self, term):
        term(2, 2)
        assert y.fit(160, 90, None, "cover") == (10, 4)


class TestCrop:
    def test_wide_terminal_crops_top_and_bottom(self, frame):
        out = y.crop_to(frame, 190 / (50 * 2))
        assert out.shape[1] == 160 and out.shape[0] < 90

    def test_narrow_terminal_crops_sides(self, frame):
        out = y.crop_to(frame, 40 / (50 * 2))
        assert out.shape[0] == 90 and out.shape[1] < 160

    def test_matching_aspect_keeps_frame(self, frame):
        assert y.crop_to(frame, 160 / 90).shape[:2] == (90, 160)


class TestRenderers:
    @pytest.mark.parametrize("name", ["pixels", "ascii", "mono"])
    def test_line_count_matches_rows(self, frame, name):
        assert len(y.RENDERERS[name](frame, 40, 10)) == 10

    def test_mono_uses_only_ramp_and_has_width(self, frame):
        lines = y.mono_lines(frame, 40, 10)
        assert all(len(line) == 40 for line in lines)
        assert set("".join(lines)) <= set(y.RAMP)

    def test_mono_dark_left_light_right(self, frame):
        line = y.mono_lines(frame, 40, 10)[0]
        assert line[0] == " " and line[-1] == "@"

    def test_color_modes_emit_truecolor_and_reset(self, frame):
        for name in ("pixels", "ascii"):
            line = y.RENDERERS[name](frame, 8, 2)[0]
            assert "\x1b[38;2;" in line and line.endswith("\x1b[0m")


class TestFriendlyError:
    @pytest.mark.parametrize("raw, expected", [
        ("Incomplete YouTube ID abc. URL looks truncated.", "Invalid URL: the video ID"),
        ("Unsupported URL: foo", "does not look like a YouTube"),
        ("Video unavailable", "Video unavailable"),
        ("Sign in to confirm your age", "sign-in or age"),
        ("Requested format is not available", "yt-dlp[default]"),
        ("<urlopen error [Errno -2] getaddrinfo failed>", "Network error"),
    ])
    def test_known_errors(self, raw, expected):
        assert expected in y.friendly_error(raw)

    def test_unknown_error_is_one_line(self):
        msg = y.friendly_error("ERROR: something odd\nsecond line")
        assert msg == "Download failed: second line"

    def test_ansi_codes_are_stripped(self):
        assert "\x1b" not in y.friendly_error("\x1b[0;31mERROR:\x1b[0m Video unavailable")


class TestStatusBar:
    def test_exact_width(self):
        assert len(y.status_bar(80, "Title", "pixels", 1.0, 65, 120)) == 80

    def test_contents(self):
        bar = y.status_bar(120, "My Video", "ascii", 1.1, 65, 125)
        assert "My Video" in bar and "ascii" in bar
        assert "brightness 110%" in bar and "01:05 / 02:05" in bar

    def test_truncates_on_narrow_terminal(self):
        assert len(y.status_bar(20, "x" * 100, "mono", 1.0, 0, None)) == 20

    def test_long_title_shrinks_but_key_hints_stay_visible(self):
        bar = y.status_bar(100, "A very long video title " * 5, "pixels", 1.0, 5, 60)
        assert len(bar) == 100
        assert bar.rstrip().endswith("s bar") and "…" in bar


class TestExport:
    def make_video(self, vdir, frames=36):
        vw = cv2.VideoWriter(str(vdir / "video.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (160, 90))
        assert vw.isOpened()
        for i in range(frames):
            f = np.zeros((90, 160, 3), np.uint8)
            cv2.circle(f, (10 + i * 3, 45), 15, (255, 255, 255), -1)
            vw.write(f)
        vw.release()

    def test_export_creates_player_and_escapes_title(self, tmp_path):
        self.make_video(tmp_path)
        (tmp_path / "meta.json").write_text(json.dumps({"id": "x", "title": "A <b> & B"}))
        page = y.export_html(tmp_path, cols=40, fps_out=12)
        assert page.name == "index.html"
        names = {p.name for p in tmp_path.iterdir()}
        assert {"index.html", "player.js", "frames.js", "video.mp4", "meta.json"} <= names
        html = page.read_text()
        assert "A &lt;b&gt; &amp; B" in html and "<b>" not in html.split("<h1>")[1].split("</h1>")[0]
        assert "video.mp4" in html

    def test_frames_js_is_valid_and_sampled(self, tmp_path):
        self.make_video(tmp_path, frames=48)
        (tmp_path / "meta.json").write_text(json.dumps({"id": "x", "title": "t"}))
        y.export_html(tmp_path, cols=40, fps_out=12)
        text = (tmp_path / "frames.js").read_text()
        assert text.startswith("window.FPS=12;window.FRAMES=")
        frames = json.loads(text.split("window.FRAMES=")[1].rstrip(";"))
        assert 23 <= len(frames) <= 25
        rows = {len(f.split("\n")) for f in frames}
        cols = {len(line) for f in frames for line in f.split("\n")}
        assert rows == {max(int(40 * 90 / 160 * 0.5), 4)} and cols == {40}

    def test_video_file_ignores_partial_downloads(self, tmp_path):
        (tmp_path / "video.mp4.part").write_bytes(b"x")
        (tmp_path / "video.mp4").write_bytes(b"x")
        assert y.video_file(tmp_path).name == "video.mp4"


class TestLibrary:
    def test_list_empty(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(y, "DATA_DIR", tmp_path / "nope")
        y.list_library()
        assert "empty" in capsys.readouterr().out

    def test_list_shows_saved_videos(self, tmp_path, monkeypatch, capsys):
        (tmp_path / "abc").mkdir()
        (tmp_path / "abc" / "meta.json").write_text(json.dumps({"id": "abc", "title": "Hello"}))
        monkeypatch.setattr(y, "DATA_DIR", tmp_path)
        y.list_library()
        out = capsys.readouterr().out
        assert "abc" in out and "Hello" in out


class TestCli:
    def run(self, monkeypatch, *argv):
        monkeypatch.setattr(sys, "argv", ["yt-ascii", *argv])
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
        y.main()

    def test_no_url_without_tty_is_usage_error(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch)
        assert e.value.code == 2
        assert "provide a YouTube URL" in capsys.readouterr().err

    def test_download_error_becomes_short_message(self, monkeypatch):
        def boom(url, height):
            raise y.DownloadError("Incomplete YouTube ID abc. looks truncated.")
        monkeypatch.setattr(y, "fetch", boom)
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch, "https://www.youtube.com/watch?v=abc")
        assert str(e.value).startswith("Error: Invalid URL")

    def test_debug_reraises(self, monkeypatch):
        def boom(url, height):
            raise y.DownloadError("x")
        monkeypatch.setattr(y, "fetch", boom)
        with pytest.raises(y.DownloadError):
            self.run(monkeypatch, "u", "--debug")

    def test_legacy_flags_still_accepted(self, monkeypatch):
        calls = {}
        monkeypatch.setattr(y, "fetch", lambda u, h: (_ for _ in ()).throw(y.DownloadError("stop")))
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch, "u", "--color", "--audio")
        assert "Error:" in str(e.value), calls


@pytest.mark.skipif(os.name == "nt", reason="pty is Unix only")
class TestPlaybackKeys:
    def test_keys_in_a_real_pty(self, tmp_path):
        import fcntl
        import pty
        import select
        import struct
        import termios
        import time

        vw = cv2.VideoWriter(str(tmp_path / "t.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (160, 90))
        for i in range(24 * 12):
            f = np.zeros((90, 160, 3), np.uint8)
            f[:, :, 2] = min(255, i)
            vw.write(f)
        vw.release()
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "from pathlib import Path\nimport ytascii as y\n"
            "y.play(Path(%r), 'pixels', None, False, 'cover', 1.0, 'Test Title', 120.0)\n"
            "print('EXITED-CLEANLY')\n"
        ) % (os.path.dirname(y.__file__), str(tmp_path / "t.mp4"))

        pid, fd = pty.fork()
        if pid == 0:
            os.execvp(sys.executable, [sys.executable, "-c", code])
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        buf = bytearray()

        def pump(seconds):
            end = time.time() + seconds
            while time.time() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    try:
                        buf.extend(os.read(fd, 65536))
                    except OSError:
                        return

        def press(key, wait=0.8):
            mark = len(buf)
            os.write(fd, key)
            pump(wait)
            return bytes(buf[mark:])

        pump(2.0)
        assert b"q quit" in press(b"s")
        assert b"brightness 110%" in press(b"+")
        assert b"| ascii |" in press(b"m")
        press(b"s", 0.4)
        assert b"q quit" not in press(b"", 0.8)
        press(b"q", 1.5)
        os.waitpid(pid, 0)
        assert b"EXITED-CLEANLY" in bytes(buf)
