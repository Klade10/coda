"""Run ringtone.py from start to finish, the way a person would."""

from __future__ import annotations

import subprocess
import sys

import pytest

from conftest import ROOT, duration, needs_ffmpeg

pytestmark = needs_ffmpeg


def run(*args, stdin=None):
    return subprocess.run([sys.executable, str(ROOT / "ringtone.py"), *args],
                          capture_output=True, text=True, input=stdin, timeout=120)


@pytest.mark.parametrize("mode,suffix,seconds", [
    ("ringtone", "ringtone", 29), ("alarm", "alarm", 29), ("text", "text tone", 5),
])
@pytest.mark.parametrize("auto", [False, True])
def test_cli_each_mode(mode, suffix, seconds, auto, quiet_loud_quiet, tmp_path):
    args = [str(quiet_loud_quiet), "--mode", mode, "--yes", "--out-dir", str(tmp_path)]
    if auto:
        args.append("--auto")
    else:
        args += ["--start", "0:10"]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    out = tmp_path / f"quiet-loud-quiet ({suffix}).m4a"
    assert out.exists()
    assert duration(out) == pytest.approx(seconds, abs=0.1)
    if auto:
        assert "Loudest passage found at 1:00" in r.stdout or "found at 1:01" in r.stdout


def test_cli_interactive_session(quiet_loud_quiet, tmp_path):
    # start at 1:00, nudge +5, jump to chorus, save, then "Done" on step 3
    r = run(str(quiet_loud_quiet), "--out-dir", str(tmp_path), stdin="1:00\n+5\na\ns\n4\n")
    assert r.returncode == 0, r.stderr
    assert "Clip 1:05.0" in r.stdout
    assert "Loudest passage" in r.stdout
    assert (tmp_path / "quiet-loud-quiet (ringtone).m4a").exists()


def test_cli_menu_local_file(quiet_loud_quiet, tmp_path):
    r = run("--menu", "--out-dir", str(tmp_path),
            stdin=f"3\n{quiet_loud_quiet}\n0\ns\n4\n")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "quiet-loud-quiet (ringtone).m4a").exists()


def test_cli_folder_of_songs(quiet_loud_quiet, tmp_path):
    r = run(str(quiet_loud_quiet.parent), "--yes", "--out-dir", str(tmp_path), "--mode", "text")
    assert r.returncode == 0, r.stderr
    assert len(list(tmp_path.glob("*(text tone).m4a"))) == 1


def test_cli_errors_are_plain():
    r = run("missing-song.mp3", "--yes")
    assert r.returncode == 1 and "File not found" in r.stderr
    r = run("https://evil.com/x.mp3", "--yes")
    assert r.returncode == 1 and "Only YouTube links" in r.stderr
    r = run("x.mp3", "--start", "soon")
    assert r.returncode == 2 and "--start must look like" in r.stderr
    r = run("x.mp3", "--mode", "doorbell")
    assert r.returncode == 2


def test_cli_help_lists_old_and_new_flags():
    r = run("--help")
    for flag in ["--start", "--yes", "--out-dir", "--download-dir", "--playlist", "--no-playlist",
                 "--download-only", "--search", "--mode", "--auto", "--ui"]:
        assert flag in r.stdout
