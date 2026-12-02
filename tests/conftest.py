"""Shared test setup: synthetic audio made with ffmpeg (no real songs, no network)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed")


def make_audio(out: Path, lavfi_filter: str) -> Path:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", lavfi_filter,
                    "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)
    return out


@pytest.fixture(scope="session")
def audio_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("audio")


@pytest.fixture(scope="session")
def quiet_loud_quiet(audio_dir) -> Path:
    """60 s quiet → 30 s loud → 60 s quiet (150 s total)."""
    out = audio_dir / "quiet-loud-quiet.mp3"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "sine=f=440:d=60,volume=0.05",
        "-f", "lavfi", "-i", "sine=f=440:d=30,volume=0.9",
        "-f", "lavfi", "-i", "sine=f=440:d=60,volume=0.05",
        "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1",
        "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)
    return out


@pytest.fixture(scope="session")
def steady_tone(audio_dir) -> Path:
    """60 s of an even tone, for duration and fade checks."""
    return make_audio(audio_dir / "steady.mp3", "sine=f=440:d=60,volume=0.5")


@pytest.fixture(scope="session")
def short_tone(audio_dir) -> Path:
    """12 s: shorter than a ringtone, longer than a text tone."""
    return make_audio(audio_dir / "short.mp3", "sine=f=440:d=12,volume=0.5")


def mean_volume(path: Path, start: float, length: float) -> float:
    """Mean volume (dB) of path[start : start+length], via ffmpeg volumedetect."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(start), "-t", str(length),
                        "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "mean_volume:" in line:
            return float(line.split("mean_volume:")[1].split()[0])
    raise AssertionError(f"no volume reading for {path}")


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())
