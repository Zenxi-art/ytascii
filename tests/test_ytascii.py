import json
import os
import re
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


class Args:
    """Stand-in for the parsed command line."""
    height = 360
    no_html = True
    export_only = False
    mode = "pixels"
    cols = None
    no_audio = True
    fit = "cover"
    brightness = 1.0
    results = 5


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
        ("query \"lofi\" page 1: Unable to download API page: ('Unable to connect to proxy', OSError())",
         "Network error"),
        ("Unable to download API page: [Errno -3] Temporary failure in name resolution", "Network error"),
    ])
    def test_known_errors(self, raw, expected):
        assert expected in y.friendly_error(raw)

    def test_unknown_error_is_one_line(self):
        msg = y.friendly_error("ERROR: something odd\nsecond line")
        assert msg == "Download failed: second line"

    def test_report_this_issue_tail_and_long_lines_are_cut(self):
        msg = y.friendly_error("ERROR: weird failure; please report this issue on https://github.com/yt-dlp")
        assert msg == "Download failed: weird failure"
        assert len(y.friendly_error("ERROR: " + "x" * 500)) <= len("Download failed: ") + 200

    def test_ansi_codes_are_stripped(self):
        assert "\x1b" not in y.friendly_error("\x1b[0;31mERROR:\x1b[0m Video unavailable")


class TestStatusBar:
    def test_exact_width(self):
        assert len(y.status_bar(80, "Title", "pixels", 1.0, 65, 120)) == 80

    def test_contents(self):
        bar = y.status_bar(140, "My Video", "ascii", 1.1, 65, 125)
        assert "My Video" in bar and "ascii" in bar
        assert "bright 110%" in bar and "01:05 / 02:05" in bar
        assert "space pause" in bar and "seek" in bar

    def test_paused_is_shown(self):
        assert "paused 00:07" in y.status_bar(140, "T", "mono", 1.0, 7, 60, paused=True)
        assert "paused" not in y.status_bar(140, "T", "mono", 1.0, 7, 60)

    def test_truncates_on_narrow_terminal(self):
        assert len(y.status_bar(20, "x" * 100, "mono", 1.0, 0, None)) == 20

    def test_long_title_shrinks_but_key_hints_stay_visible(self):
        bar = y.status_bar(140, "A very long video title " * 5, "pixels", 1.0, 5, 60)
        assert len(bar) == 140 and "…" in bar and bar.rstrip().endswith("s bar")

    def test_compact_hints_keep_a_readable_title_on_100_columns(self):
        bar = y.status_bar(100, "A very long video title " * 5, "pixels", 1.0, 5, 60)
        assert len(bar) == 100 and "…" in bar and "A very long video" in bar
        assert bar.rstrip().endswith("s") and "space" in bar and "←→" in bar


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


class TestParseKeys:
    @pytest.mark.parametrize("data, expected", [
        (b"\x1b[C", ["RIGHT"]),
        (b"\x1b[D", ["LEFT"]),
        (b"\x1bOC", ["RIGHT"]),
        (b"\x1bOD", ["LEFT"]),
        (b"\x1b[A\x1b[B", ["UP", "DOWN"]),
        (b"\x1b[D\x1b[D\x1b[C", ["LEFT", "LEFT", "RIGHT"]),
        (b"\x1b[1;5C", ["RIGHT"]),
        (b"\x1b[3~", []),
        (b"\x1b", ["\x1b"]),
        (b" qm", [" ", "q", "m"]),
        (b"a\x1b[Cb", ["a", "RIGHT", "b"]),
        (b"\x1b[", []),
    ])
    def test_sequences(self, data, expected):
        assert y.parse_keys(data) == expected


class TestClock:
    @pytest.fixture
    def fake_time(self, monkeypatch):
        now = {"t": 100.0}
        monkeypatch.setattr(y.time, "perf_counter", lambda: now["t"])
        return now

    def test_runs_with_wall_time(self, fake_time):
        c = y.Clock()
        fake_time["t"] += 3
        assert c.now() == pytest.approx(3)

    def test_pause_freezes_and_resume_continues(self, fake_time):
        c = y.Clock()
        fake_time["t"] += 2
        c.pause()
        fake_time["t"] += 10
        assert c.now() == pytest.approx(2) and c.paused
        c.resume()
        fake_time["t"] += 1
        assert c.now() == pytest.approx(3) and not c.paused

    def test_seek_while_running_and_paused(self, fake_time):
        c = y.Clock()
        fake_time["t"] += 4
        c.seek(30)
        fake_time["t"] += 1
        assert c.now() == pytest.approx(31)
        c.pause()
        c.seek(7)
        fake_time["t"] += 5
        assert c.now() == pytest.approx(7)

    def test_double_pause_and_resume_are_harmless(self, fake_time):
        c = y.Clock()
        fake_time["t"] += 2
        c.pause()
        c.pause()
        fake_time["t"] += 5
        c.resume()
        c.resume()
        fake_time["t"] += 1
        assert c.now() == pytest.approx(3)


class TestAudio:
    def test_start_uses_seek_position_and_stop_terminates(self, monkeypatch, tmp_path):
        calls = []

        class FakeProc:
            def __init__(self, cmd, **kw):
                calls.append(cmd)
                self.terminated = False

            def terminate(self):
                self.terminated = True

            def wait(self, timeout=None):
                return 0

        monkeypatch.setattr(y.shutil, "which", lambda name: "/usr/bin/" + name)
        monkeypatch.setattr(y.subprocess, "Popen", FakeProc)
        snd = y.Audio(tmp_path / "v.mp4", True)
        snd.start(0)
        first = snd.proc
        snd.start(12.345)
        assert first.terminated
        assert calls[0][calls[0].index("-ss") + 1] == "0.00"
        assert calls[1][calls[1].index("-ss") + 1] == "12.35" or calls[1][calls[1].index("-ss") + 1] == "12.34"
        assert calls[1][0] == "/usr/bin/ffplay" and "-nodisp" in calls[1]
        snd.stop()
        assert snd.proc is None

    def test_disabled_or_missing_ffplay_does_nothing(self, monkeypatch, tmp_path):
        monkeypatch.setattr(y.shutil, "which", lambda name: None)
        snd = y.Audio(tmp_path / "v.mp4", True)
        snd.start(3)
        snd.stop()
        assert snd.exe is None and snd.proc is None
        assert y.Audio(tmp_path / "v.mp4", False).exe is None


class TestUrlDetection:
    @pytest.mark.parametrize("text", [
        "https://www.youtube.com/watch?v=6p5AIOEodKk",
        "http://youtu.be/6p5AIOEodKk",
        "www.youtube.com/watch?v=6p5AIOEodKk",
        "youtu.be/6p5AIOEodKk",
        "https://www.youtube.com/watch?v=6p5AIOEodKk&list=RDabc&index=2",
    ])
    def test_urls(self, text):
        assert y.looks_like_url(text)

    @pytest.mark.parametrize("text", [
        "daft punk around the world", "lofi", "how to use youtube.com/ search", "", "   ",
    ])
    def test_not_urls(self, text):
        assert not y.looks_like_url(text)


class TestSearch:
    def fake_ydl(self, monkeypatch, info):
        seen = {}

        class FakeYDL:
            def __init__(self, opts):
                seen["opts"] = opts

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def extract_info(self, query, download=True):
                seen["query"] = query
                seen["download"] = download
                return info

        monkeypatch.setattr(y, "YoutubeDL", FakeYDL)
        return seen

    def test_builds_search_query_and_maps_results(self, monkeypatch):
        info = {"entries": [
            {"id": "aaaaaaaaaaa", "title": "First", "channel": "Chan", "duration": 215},
            None,
            {"title": "no id"},
            {"id": "bbbbbbbbbbb", "uploader": "Up", "duration": None},
        ]}
        seen = self.fake_ydl(monkeypatch, info)
        results = y.search_videos("daft punk", 3)
        assert seen["query"] == "ytsearch3:daft punk" and seen["download"] is False
        assert seen["opts"]["extract_flat"] is True
        assert [r["id"] for r in results] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
        assert results[0]["url"] == "https://www.youtube.com/watch?v=aaaaaaaaaaa"
        assert results[1]["title"] == "bbbbbbbbbbb" and results[1]["channel"] == "Up"

    def test_empty_and_missing_entries(self, monkeypatch):
        self.fake_ydl(monkeypatch, {"entries": []})
        assert y.search_videos("x") == []
        self.fake_ydl(monkeypatch, None)
        assert y.search_videos("x") == []

    @pytest.mark.parametrize("seconds, text", [
        (None, "--:--"), (0, "--:--"), (59, "0:59"), (215, "3:35"), (3600, "1:00:00"), (3725, "1:02:05"),
    ])
    def test_format_duration(self, seconds, text):
        assert y.format_duration(seconds) == text

    def test_print_results_numbers_from_one(self, capsys, term):
        term(100, 30)
        y.print_results([
            {"id": "a", "title": "One", "channel": "C1", "duration": 65, "url": "u1"},
            {"id": "b", "title": "Two", "channel": "", "duration": None, "url": "u2"},
        ])
        out = capsys.readouterr().out
        assert re.search(r"1\.\s+1:05\s+One\s+·\s+C1", out)
        assert re.search(r"2\.\s+--:--\s+Two\s*$", out, re.M)

    def test_print_results_fits_terminal_width(self, capsys, term):
        term(40, 30)
        y.print_results([{"id": "a", "title": "T" * 200, "channel": "C", "duration": 5, "url": "u"}])
        assert all(len(line) < 40 for line in capsys.readouterr().out.splitlines())


class TestResolve:
    RESULTS = [
        {"id": "a" * 11, "title": "One", "channel": "", "duration": 1, "url": "URL-1"},
        {"id": "b" * 11, "title": "Two", "channel": "", "duration": 2, "url": "URL-2"},
        {"id": "c" * 11, "title": "Three", "channel": "", "duration": 3, "url": "URL-3"},
    ]

    @staticmethod
    def asker(answers):
        it = iter(answers)
        return lambda prompt="": next(it)

    def test_url_passes_through_without_search(self, monkeypatch):
        monkeypatch.setattr(y, "search_videos", lambda *a: pytest.fail("must not search"))
        assert y.resolve("https://youtu.be/x", 5, self.asker([])) == "https://youtu.be/x"

    def test_picking_a_number_returns_that_video(self, monkeypatch, capsys):
        monkeypatch.setattr(y, "search_videos", lambda q, n: self.RESULTS)
        assert y.resolve("lofi", 5, self.asker(["2"])) == "URL-2"
        assert "Searching for: lofi" in capsys.readouterr().out

    def test_enter_goes_back(self, monkeypatch):
        monkeypatch.setattr(y, "search_videos", lambda q, n: self.RESULTS)
        assert y.resolve("lofi", 5, self.asker([""])) is None

    def test_bad_number_asks_again_without_searching_again(self, monkeypatch, capsys):
        calls = []
        monkeypatch.setattr(y, "search_videos", lambda q, n: calls.append(q) or self.RESULTS)
        assert y.resolve("lofi", 5, self.asker(["9", "0", "3"])) == "URL-3"
        assert calls == ["lofi"]
        assert "no number 9" in capsys.readouterr().out

    def test_typing_words_starts_a_new_search(self, monkeypatch):
        calls = []
        monkeypatch.setattr(y, "search_videos", lambda q, n: calls.append(q) or self.RESULTS)
        assert y.resolve("lofi", 5, self.asker(["jazz", "1"])) == "URL-1"
        assert calls == ["lofi", "jazz"]

    def test_typing_a_link_at_the_pick_prompt_plays_it(self, monkeypatch):
        monkeypatch.setattr(y, "search_videos", lambda q, n: self.RESULTS)
        assert y.resolve("lofi", 5, self.asker(["https://youtu.be/zzz"])) == "https://youtu.be/zzz"

    def test_no_results(self, monkeypatch, capsys):
        monkeypatch.setattr(y, "search_videos", lambda q, n: [])
        assert y.resolve("zzzz", 5, self.asker([])) is None
        assert "No results" in capsys.readouterr().out

    def test_count_is_forwarded(self, monkeypatch):
        seen = []
        monkeypatch.setattr(y, "search_videos", lambda q, n: seen.append(n) or [])
        y.resolve("x", 8, self.asker([]))
        assert seen == [8]


class TestSession:
    @staticmethod
    def asker(answers):
        it = iter(answers)

        def ask(prompt=""):
            try:
                a = next(it)
            except StopIteration:
                raise AssertionError("asked more questions than expected: " + prompt)
            if isinstance(a, BaseException):
                raise a
            return a
        return ask

    def test_banner_then_play_link_then_quit(self, monkeypatch, capsys):
        played = []
        monkeypatch.setattr(y, "play_url", lambda url, a: played.append(url))
        y.run_session(Args, self.asker(["  'https://youtu.be/abc'  ", ""]))
        out = capsys.readouterr().out
        assert "██╗" in out and "Play any YouTube video" in out
        assert played == ["https://youtu.be/abc"]

    def test_search_pick_play_and_prompt_again(self, monkeypatch):
        played = []
        results = [{"id": "a", "title": "A", "channel": "", "duration": 1, "url": "URL-A"},
                   {"id": "b", "title": "B", "channel": "", "duration": 1, "url": "URL-B"}]
        monkeypatch.setattr(y, "search_videos", lambda q, n: results)
        monkeypatch.setattr(y, "play_url", lambda url, a: played.append(url))
        y.run_session(Args, self.asker(["daft punk", "2", "https://youtu.be/second", ""]))
        assert played == ["URL-B", "https://youtu.be/second"]

    def test_errors_are_printed_and_the_prompt_returns(self, monkeypatch, capsys):
        def boom(url, a):
            raise y.DownloadError("Video unavailable")
        monkeypatch.setattr(y, "play_url", boom)
        y.run_session(Args, self.asker(["https://youtu.be/x", ""]))
        assert "Error: Video unavailable" in capsys.readouterr().out

    def test_search_failure_returns_to_prompt(self, monkeypatch, capsys):
        def boom(q, n):
            raise y.DownloadError("<urlopen error getaddrinfo failed>")
        monkeypatch.setattr(y, "search_videos", boom)
        y.run_session(Args, self.asker(["lofi", ""]))
        assert "Network error" in capsys.readouterr().out

    @pytest.mark.parametrize("exc", [EOFError(), KeyboardInterrupt()])
    def test_ctrl_d_and_ctrl_c_at_prompt_exit_cleanly(self, monkeypatch, exc):
        monkeypatch.setattr(y, "play_url", lambda *a: pytest.fail("nothing to play"))
        y.run_session(Args, self.asker([exc]))

    def test_ctrl_c_while_picking_goes_back_to_the_prompt(self, monkeypatch):
        monkeypatch.setattr(y, "search_videos", lambda q, n: [
            {"id": "a", "title": "A", "channel": "", "duration": 1, "url": "URL-A"}])
        y.run_session(Args, self.asker(["lofi", KeyboardInterrupt(), ""]))


class TestPlayUrl:
    def test_export_only_prints_page_and_does_not_play(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(y, "fetch", lambda url, h: tmp_path)
        monkeypatch.setattr(y, "play", lambda *a, **k: pytest.fail("must not play"))
        args = type("A", (Args,), {"export_only": True})
        y.play_url("https://youtu.be/x", args)
        assert str(tmp_path / "index.html") in capsys.readouterr().out

    def test_plays_with_options_and_metadata(self, monkeypatch, tmp_path):
        (tmp_path / "meta.json").write_text(json.dumps({"id": "x", "title": "Song", "duration": 90}))
        (tmp_path / "video.mp4").write_bytes(b"x")
        monkeypatch.setattr(y, "fetch", lambda url, h: tmp_path)
        seen = {}
        monkeypatch.setattr(y, "play", lambda *a, **k: seen.setdefault("args", a))
        args = type("A", (Args,), {"mode": "ascii", "no_audio": False, "fit": "stretch", "brightness": 1.2})
        y.play_url("https://youtu.be/x", args)
        path, mode, cols, audio, fit, gain, title, duration = seen["args"]
        assert path.name == "video.mp4" and mode == "ascii" and cols is None
        assert audio is True and fit == "stretch" and gain == 1.2
        assert title == "Song" and duration == 90


class TestCli:
    def run(self, monkeypatch, *argv, tty=False):
        monkeypatch.setattr(sys, "argv", ["yt-ascii", *argv])
        monkeypatch.setattr(sys.stdin, "isatty", lambda: tty)
        y.main()

    def test_no_url_without_tty_is_usage_error(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch)
        assert e.value.code == 2
        assert "provide a YouTube URL" in capsys.readouterr().err

    def test_no_arguments_in_a_terminal_starts_the_session(self, monkeypatch):
        started = []
        monkeypatch.setattr(y, "run_session", lambda a: started.append(a))
        self.run(monkeypatch, tty=True)
        assert len(started) == 1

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
            self.run(monkeypatch, "https://youtu.be/abc12345678", "--debug")

    def test_legacy_flags_still_accepted(self, monkeypatch):
        def boom(url, height):
            raise y.DownloadError("stop")
        monkeypatch.setattr(y, "fetch", boom)
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch, "https://youtu.be/abc12345678", "--color", "--audio")
        assert "Error:" in str(e.value)

    def test_search_words_need_a_terminal(self, monkeypatch):
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch, "daft", "punk")
        assert "interactive terminal" in str(e.value)

    def test_search_words_are_joined_resolved_and_played(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(y, "resolve", lambda text, n, ask=input: seen.update(text=text, n=n) or "URL-X")
        monkeypatch.setattr(y, "play_url", lambda url, a: seen.update(url=url))
        self.run(monkeypatch, "daft", "punk", "around", "--results", "7", tty=True)
        assert seen == {"text": "daft punk around", "n": 7, "url": "URL-X"}

    def test_going_back_at_the_pick_prompt_plays_nothing(self, monkeypatch):
        monkeypatch.setattr(y, "resolve", lambda *a, **k: None)
        monkeypatch.setattr(y, "play_url", lambda *a: pytest.fail("nothing to play"))
        self.run(monkeypatch, "lofi", tty=True)

    def test_search_error_is_a_short_message(self, monkeypatch):
        def boom(*a, **k):
            raise y.DownloadError("<urlopen error getaddrinfo failed>")
        monkeypatch.setattr(y, "resolve", boom)
        with pytest.raises(SystemExit) as e:
            self.run(monkeypatch, "lofi", tty=True)
        assert str(e.value).startswith("Error: Network error")


@pytest.mark.skipif(os.name == "nt", reason="pty is Unix only")
class TestPlaybackInATerminal:
    """Runs the player in a real pseudo-terminal and presses keys."""

    class Session:
        def __init__(self, tmp_path, seconds=12, audio=False, path_prefix=None):
            import fcntl
            import pty
            import struct
            import termios
            vw = cv2.VideoWriter(str(tmp_path / "t.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (160, 90))
            for i in range(24 * seconds):
                f = np.zeros((90, 160, 3), np.uint8)
                f[:, :, 2] = min(255, i)
                vw.write(f)
            vw.release()
            code = (
                "import sys; sys.path.insert(0, %r)\n"
                "from pathlib import Path\nimport ytascii as y\n"
                "y.play(Path(%r), 'pixels', None, %r, 'cover', 1.0, 'Test Title', None)\n"
                "print('EXITED-CLEANLY')\n"
            ) % (os.path.dirname(y.__file__), str(tmp_path / "t.mp4"), audio)
            env = dict(os.environ)
            if path_prefix:
                env["PATH"] = str(path_prefix) + os.pathsep + env["PATH"]
            self.pid, self.fd = pty.fork()
            if self.pid == 0:
                os.execvpe(sys.executable, [sys.executable, "-c", code], env)
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
            self.buf = bytearray()

        def pump(self, seconds):
            import select
            import time
            end = time.time() + seconds
            while time.time() < end:
                if select.select([self.fd], [], [], 0.05)[0]:
                    try:
                        self.buf.extend(os.read(self.fd, 65536))
                    except OSError:
                        return

        def press(self, key, wait=0.8):
            mark = len(self.buf)
            os.write(self.fd, key)
            self.pump(wait)
            return bytes(self.buf[mark:])

        def clock(self, chunk, paused):
            pattern = rb"paused (\d\d):(\d\d) /" if paused else rb"\| (\d\d):(\d\d) /"
            m = re.findall(pattern, chunk)
            assert m, "no status bar clock in output"
            return int(m[-1][0]) * 60 + int(m[-1][1])

        def finish(self):
            self.press(b"q", 1.5)
            os.waitpid(self.pid, 0)
            return b"EXITED-CLEANLY" in bytes(self.buf)

    def test_s_plus_m_and_q(self, tmp_path):
        s = self.Session(tmp_path)
        s.pump(2.0)
        assert b"q quit" in s.press(b"s")
        assert b"bright 110%" in s.press(b"+")
        assert b"| ascii |" in s.press(b"m")
        s.press(b"s", 0.4)
        assert b"q quit" not in s.press(b"", 0.8)
        assert s.finish()

    def test_space_pauses_the_clock_and_resumes(self, tmp_path):
        s = self.Session(tmp_path)
        s.pump(1.5)
        s.press(b"s")
        chunk = s.press(b" ", 0.7)
        assert b"paused" in chunk
        t1 = s.clock(chunk, paused=True)
        s.pump(2.0)
        t2 = s.clock(s.press(b"+", 0.6), paused=True)
        assert t2 == t1
        resumed = s.press(b" ", 2.2)
        assert b"paused" not in resumed[-400:]
        assert s.clock(resumed, paused=False) >= t1 + 1
        assert s.finish()

    def test_arrows_seek_and_audio_restarts_at_the_new_position(self, tmp_path):
        bindir = tmp_path / "bin"
        bindir.mkdir()
        log = tmp_path / "ffplay.log"
        fake = bindir / "ffplay"
        fake.write_text('#!/bin/sh\necho "$@" >> %s\nexec sleep 60\n' % log)
        fake.chmod(0o755)
        s = self.Session(tmp_path, seconds=20, audio=True, path_prefix=bindir)
        s.pump(1.5)
        s.press(b"s")
        s.press(b" ", 0.6)
        after_right = s.clock(s.press(b"\x1b[C", 0.8), paused=True)
        after_left = s.clock(s.press(b"\x1b[D", 0.8), paused=True)
        assert after_right - after_left == 5
        s.press(b" ", 1.0)
        playing_before = s.clock(s.press(b"", 0.5), paused=False)
        playing_after = s.clock(s.press(b"\x1b[C", 0.8), paused=False)
        assert playing_after - playing_before >= 5
        assert s.finish()
        starts = [float(m) for m in re.findall(r"-ss ([0-9.]+)", log.read_text())]
        assert len(starts) >= 3, starts
        assert starts[0] == 0.0
        assert abs(starts[1] - after_left) <= 1.0
        assert starts[2] - starts[1] >= 4.0

    def test_left_at_the_start_clamps_to_zero(self, tmp_path):
        s = self.Session(tmp_path)
        s.pump(1.0)
        s.press(b"s")
        s.press(b" ", 0.6)
        chunk = s.press(b"\x1b[D\x1b[D\x1b[D", 0.9)
        assert s.clock(chunk, paused=True) == 0
        assert s.finish()
