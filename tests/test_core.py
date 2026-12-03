from __future__ import annotations

import math
import os
from pathlib import Path

import pytest

from coda import core
from conftest import duration, mean_volume, needs_ffmpeg

FIXTURES = Path(__file__).parent / "fixtures"


# --------------------------------------------------------------------- B3: find the chorus
@needs_ffmpeg
def test_measure_loudness_one_value_per_second(quiet_loud_quiet):
    levels = core.measure_loudness(quiet_loud_quiet)
    assert 149 <= len(levels) <= 151
    assert max(levels[65:85]) - max(levels[10:50]) > 20      # loud middle really is louder


@needs_ffmpeg
def test_loudest_start_lands_on_the_loud_part(quiet_loud_quiet):
    levels = core.measure_loudness(quiet_loud_quiet)
    start = core.find_loudest_start(levels, 29)
    assert abs(start - 60) <= 1


def test_find_loudest_start_pure():
    levels = [-30.0] * 50 + [-10.0] * 10 + [-30.0] * 40
    assert core.find_loudest_start(levels, 10) == 50.0


def test_find_loudest_start_skips_edge_silence():
    # loud click in leading silence must not win over the music
    levels = [-70.0] * 5 + [-20.0] * 40 + [-15.0] * 10 + [-20.0] * 20 + [-70.0] * 10
    start = core.find_loudest_start(levels, 10)
    assert start == 45.0


def test_find_loudest_start_edge_cases():
    assert core.find_loudest_start([], 29) == 0.0
    assert core.find_loudest_start([-20.0] * 10, 29) == 0.0          # song shorter than clip
    assert core.find_loudest_start([-70.0] * 100, 29) == 0.0         # all silent
    levels = [-70.0] * 50 + [-20.0] * 5 + [-70.0] * 45                # audible bit shorter than clip
    assert core.find_loudest_start(levels, 29) == 50.0


def test_window_loudness_is_energy_average():
    assert core.window_loudness([-20.0] * 10, 0, 10) == pytest.approx(-20.0)
    mixed = core.window_loudness([-10.0, -70.0], 0, 2)
    assert -14 < mixed < -12          # energy average (≈ −13 dB), not the plain mean (−40)


def test_parse_loudness_output_averages_tenths():
    text = "\n".join(f"frame:{i} pts:{i} pts_time:{i / 10}\nlavfi.r128.M=-20.000" for i in range(20))
    text += "\nframe:20 pts:20 pts_time:2.0\nlavfi.r128.M=-inf"
    levels = core.parse_loudness_output(text)
    assert levels[:2] == [pytest.approx(-20.0), pytest.approx(-20.0)]
    assert levels[2] == core.FLOOR_DB


# --------------------------------------------------------------------- B2: modes
@needs_ffmpeg
@pytest.mark.parametrize("name", list(core.MODES))
def test_each_mode_length_and_fades(name, steady_tone, tmp_path):
    mode = core.MODES[name]
    plan = core.plan_clip(steady_tone, 60.0, 10.0, mode)
    out = core.render_clip(plan, core.output_path_for(steady_tone, tmp_path, mode))

    assert out.name == f"steady ({mode.suffix}).m4a"
    assert duration(out) == pytest.approx(mode.seconds, abs=0.1)

    middle = mean_volume(out, mode.seconds / 2 - 0.25, 0.5)
    assert mean_volume(out, 0, 0.05) < middle - 6                     # fades in
    assert mean_volume(out, mode.seconds - 0.06, 0.05) < middle - 6   # fades out


@needs_ffmpeg
def test_alarm_fades_in_gently(steady_tone, tmp_path):
    def level_at_2s(mode):
        plan = core.plan_clip(steady_tone, 60.0, 0.0, mode)
        out = core.render_clip(plan, tmp_path / f"{mode.name}.m4a")
        return mean_volume(out, 1.9, 0.2), mean_volume(out, 10, 0.5)

    ring_2s, ring_mid = level_at_2s(core.MODES["ringtone"])   # 1 s fade: full by 2 s
    alarm_2s, alarm_mid = level_at_2s(core.MODES["alarm"])    # 4 s fade: still quieter
    assert ring_2s == pytest.approx(ring_mid, abs=1.5)
    assert alarm_2s < alarm_mid - 3


def test_mode_values_stay_under_ios_limit():
    assert core.MODES["ringtone"].seconds < 30
    assert core.MODES["alarm"].seconds < 30
    assert core.MODES["alarm"].fade_in > core.MODES["ringtone"].fade_in
    assert core.MODES["text"].seconds == 5
    with pytest.raises(core.RingtoneError):
        core.get_mode("doorbell")


# --------------------------------------------------------------------- times and plans
@pytest.mark.parametrize("text,seconds", [
    ("75", 75), ("75.5", 75.5), ("1:15", 75), ("0:01:15", 75), (" 2:00 ", 120), ("0", 0),
])
def test_parse_time_ok(text, seconds):
    assert core.parse_time(text) == pytest.approx(seconds)


@pytest.mark.parametrize("text", ["", "abc", "1:2:3:4", "-5", "1:-5", "nan", "inf", "1::2"])
def test_parse_time_rejects(text):
    with pytest.raises(ValueError):
        core.parse_time(text)


def test_plan_clip_stays_inside_song():
    song = Path("/x.mp3")
    assert core.plan_clip(song, 200, 190).start == pytest.approx(171)        # pulled back
    assert core.plan_clip(song, 200, -10).start == 0                         # not negative
    p = core.plan_clip(song, 12, 5)                                          # short song
    assert (p.start, p.length) == (0, 12)
    text = core.plan_clip(song, 12, 5, core.MODES["text"])
    assert (text.start, text.length) == (5, 5)
    assert core.plan_clip(song, 12, 100, core.MODES["text"]).end == pytest.approx(12)
    assert core.plan_clip(song, 200, math.nan).start == 0
    assert core.plan_clip(song, 200, math.inf).start == 0


def test_output_names_never_overwrite(tmp_path):
    song = Path("/music/Song.mp3")
    first = core.output_path_for(song, tmp_path, core.MODES["alarm"])
    assert first.name == "Song (alarm).m4a"
    first.write_bytes(b"x")
    assert core.output_path_for(song, tmp_path, core.MODES["alarm"]).name == "Song (alarm) 2.m4a"
    assert core.output_path_for(song, tmp_path, core.MODES["text"]).name == "Song (text tone).m4a"


# --------------------------------------------------------------------- links (security item 2)
@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com/watch?v=dQw4w9WgXcQ",
    "http://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://www.youtube.com/playlist?list=PL123",
    "  https://YOUTU.BE/dQw4w9WgXcQ  ",
])
def test_is_url_accepts_youtube(url):
    assert core.is_url(url)


@pytest.mark.parametrize("url", [
    "https://evil.com/youtube.com",
    "https://youtube.com.evil.com/watch?v=x",
    "https://evil.com/?u=https://youtube.com",
    "http://youtube.com@evil.com/watch",
    "ftp://youtube.com/x",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "data:x.mp3",
    "youtube.com/watch?v=x",
    "Song.mp3",
    "",
])
def test_is_url_rejects_everything_else(url):
    assert not core.is_url(url)


def test_playlist_detection():
    assert core.is_playlist_only_url("https://www.youtube.com/playlist?list=PL1")
    assert not core.is_playlist_only_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1")
    assert core.has_playlist("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1")
    assert not core.has_playlist("https://youtu.be/dQw4w9WgXcQ")


# --------------------------------------------------------------------- B1: search
def test_parse_search_output_sample():
    results = core.parse_search_output((FIXTURES / "ytsearch.txt").read_text())
    assert [r.video_id for r in results] == ["dQw4w9WgXcQ", "abcDEF12345", "ZZ_-zz_-ZZ0", "xyzXYZ09876"]
    first = results[0]
    assert (first.title, first.channel, first.duration) == (
        "Midnight Drive (Official Audio)", "Example Artist", "3:20")
    assert first.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    last = results[-1]
    assert (last.title, last.channel, last.duration) == ("(untitled)", "", "")


def test_watch_url_rejects_bad_ids():
    for bad in ["", "short", "dQw4w9WgXcQ&x=1", "../../etc/pa", "dQw4w9WgXc Q"]:
        with pytest.raises(core.RingtoneError):
            core.watch_url(bad)


class FakeRun:
    """Stands in for subprocess.run / Popen and records the command."""

    def __init__(self, stdout=""):
        self.cmds = []
        self.stdout = stdout

    def __call__(self, cmd, *a, **kw):
        self.cmds.append(cmd)
        assert isinstance(cmd, list) and not kw.get("shell")
        return type("R", (), {"returncode": 0, "stdout": self.stdout, "stderr": ""})()


def test_search_command_is_safe(monkeypatch):
    fake = FakeRun((FIXTURES / "ytsearch.txt").read_text())
    monkeypatch.setattr(core.subprocess, "run", fake)
    monkeypatch.setattr(core, "check_tools", lambda *t: None)
    monkeypatch.setattr(core.paths, "tool", lambda t: f"/fake/bin/{t}")
    results = core.search_youtube("--exec rm -rf ~  artist   song")
    assert len(results) == 4
    cmd = fake.cmds[0]
    assert cmd[0].endswith("yt-dlp") and cmd[1] == "--ignore-config"
    assert cmd[-2] == "--"
    assert cmd[-1] == "ytsearch5:--exec rm -rf ~ artist song"   # one argument, after --


def test_search_rejects_empty_and_huge():
    with pytest.raises(core.RingtoneError):
        core.search_youtube("   ")
    with pytest.raises(core.RingtoneError):
        core.search_youtube("x" * 500)


# --------------------------------------------------------------------- downloads (items 1, 4, 5)
def test_download_command_has_limits_and_ignores_config(monkeypatch, tmp_path):
    fake = FakeRun()
    monkeypatch.setattr(core.subprocess, "run", fake)
    monkeypatch.setattr(core, "check_tools", lambda *t: None)
    monkeypatch.setattr(core.paths, "tool", lambda t: f"/fake/bin/{t}")
    with pytest.raises(core.RingtoneError):      # nothing "downloaded" by the fake
        core.download_audio("https://youtu.be/dQw4w9WgXcQ", tmp_path, first_only=True)
    cmd = fake.cmds[0]
    assert cmd[0].endswith("yt-dlp") and cmd[1] == "--ignore-config"
    assert cmd[-2:] == ["--", "https://youtu.be/dQw4w9WgXcQ"]
    assert "--ffmpeg-location" in cmd and "--no-js-runtimes" in cmd
    assert any(a.startswith("deno:/") for a in cmd)          # pinned deno, absolute path
    joined = " ".join(cmd)
    assert "--max-filesize 50M" in joined
    assert "--match-filters duration < 900" in joined
    assert "--playlist-items 1:1" in joined


def test_download_playlist_limit(monkeypatch, tmp_path):
    fake = FakeRun()
    monkeypatch.setattr(core.subprocess, "run", fake)
    monkeypatch.setattr(core, "check_tools", lambda *t: None)
    monkeypatch.setattr(core.paths, "tool", lambda t: f"/fake/bin/{t}")
    with pytest.raises(core.RingtoneError):
        core.download_audio("https://www.youtube.com/playlist?list=PL1", tmp_path)
    assert "--playlist-items 1:50" in " ".join(fake.cmds[0])
    assert "--yes-playlist" in fake.cmds[0]


def test_download_rejects_other_sites(tmp_path):
    with pytest.raises(core.RingtoneError, match="Only YouTube"):
        core.download_audio("https://evil.com/song.mp3", tmp_path)


def test_download_requires_deno(monkeypatch, tmp_path):
    monkeypatch.setattr(core.paths, "tool", lambda t: None if t == "deno" else "/usr/bin/" + t)
    with pytest.raises(core.RingtoneError, match="brew install deno"):
        core.download_audio("https://youtu.be/dQw4w9WgXcQ", tmp_path)


# --------------------------------------------------------------------- ffmpeg paths (item 3)
@needs_ffmpeg
def test_protocol_looking_file_name_is_read_as_a_file(steady_tone, tmp_path, monkeypatch):
    tricky = tmp_path / "data:x.mp3"
    tricky.write_bytes(steady_tone.read_bytes())
    monkeypatch.chdir(tmp_path)
    assert core.get_duration(Path("data:x.mp3")) == pytest.approx(60, abs=0.2)
    plan = core.plan_clip(Path("data:x.mp3"), 60, 0, core.MODES["text"])
    out = core.render_clip(plan, Path("out.m4a"))
    assert duration(out) == pytest.approx(5, abs=0.1)


def test_every_ffmpeg_call_whitelists_files():
    assert core.FFMPEG_ARGS[-2:] == ["-protocol_whitelist", "file"]
    assert core.FFPROBE_ARGS[-2:] == ["-protocol_whitelist", "file"]
    assert Path(core.ffmpeg_cmd()[0]).is_absolute()


def test_no_shell_true_anywhere():
    root = Path(__file__).resolve().parent.parent
    for f in [root / "ringtone.py", *(root / "coda").glob("*.py")]:
        assert "shell=True" not in f.read_text(), f


def test_safe_path_is_absolute():
    assert core.safe_path("data:x.mp3").is_absolute()
    assert str(core.safe_path("data:x.mp3")).startswith(os.sep)
