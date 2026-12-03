"""Coda core: every piece of real work, with no printing and no input().

Used by both the command line (ringtone.py) and the desktop window (coda/api.py).
Every external program is run with an argument list (never through a shell).
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from coda import paths
from coda.paths import (DEFAULT_DOWNLOAD_DIR, ICLOUD_DRIVE, ICLOUD_RINGTONES,  # noqa: F401
                        PROJECT_DIR)

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
AUDIO_BITRATE = "192k"
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus",
                    ".aiff", ".aif", ".webm"}

# Download limits (security review, item 4)
MAX_FILESIZE = "50M"
MAX_DURATION_SECONDS = 900
MAX_PLAYLIST_ITEMS = 50

SILENCE_DB = -50.0            # quieter than this at the very start/end counts as silence
FLOOR_DB = -70.0              # anything quieter is reported as this

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com",
                 "music.youtube.com", "youtu.be"}
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

TOOL_HINTS = {
    "ffmpeg": "brew install ffmpeg",
    "ffprobe": "brew install ffmpeg",
    "yt-dlp": "brew install yt-dlp",
    "deno": "brew install deno",
}


class RingtoneError(Exception):
    """A problem we can explain to the user in plain words."""


# ---------------------------------------------------------------------------
# Modes ("Editions")
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Mode:
    name: str          # id used on the command line and by the page
    label: str         # shown to people
    seconds: float     # clip length
    fade_in: float
    fade_out: float
    suffix: str        # goes in the file name: "<song> (<suffix>).m4a"


# iOS 26 rejects tones of 30 s or longer, so 29 s keeps a safe margin.
MODES: dict[str, Mode] = {
    "ringtone": Mode("ringtone", "Ringtone", 29.0, 1.0, 2.0, "ringtone"),
    "alarm": Mode("alarm", "Alarm", 29.0, 4.0, 2.0, "alarm"),
    "text": Mode("text", "Text tone", 5.0, 0.1, 0.5, "text tone"),
}
DEFAULT_MODE = MODES["ringtone"]


def get_mode(name: str) -> Mode:
    try:
        return MODES[name]
    except KeyError:
        raise RingtoneError(f"Unknown mode '{name}'. Use one of: {', '.join(MODES)}.")


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
def missing_tools(*tools: str) -> list[str]:
    return [t for t in tools if paths.tool(t) is None]


def tool(name: str) -> str:
    """Absolute path of a tool (app bundle first, then PATH), or a plain error."""
    found = paths.tool(name)
    if found is None:
        check_tools(name)        # raises with the install hint
    return found  # type: ignore[return-value]


def check_tools(*tools: str) -> None:
    missing = missing_tools(*tools)
    if missing:
        if paths.FROZEN:
            raise RingtoneError(f"Coda's copy of {', '.join(missing)} is missing. "
                                "Download Coda again and replace the app.")
        fixes = sorted({TOOL_HINTS[t] for t in missing})
        raise RingtoneError(f"Missing: {', '.join(missing)}. On a Mac, install with:  "
                            + "  and  ".join(fixes))


# ---------------------------------------------------------------------------
# Links and paths
# ---------------------------------------------------------------------------
def is_url(text: str) -> bool:
    """True only for http(s) links on YouTube's own hosts."""
    try:
        parsed = urlparse(text.strip())
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("http", "https") and host in YOUTUBE_HOSTS


def is_playlist_only_url(url: str) -> bool:
    """True for .../playlist?list=... (a playlist with no single video picked)."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    return ("list" in query and "v" not in query
            and (parsed.hostname or "").lower() != "youtu.be")


def has_playlist(url: str) -> bool:
    return "list" in parse_qs(urlparse(url).query)


def watch_url(video_id: str) -> str:
    if not VIDEO_ID_RE.match(video_id):
        raise RingtoneError("That search result doesn't look like a YouTube video.")
    return f"https://www.youtube.com/watch?v={video_id}"


def safe_path(path: Path | str) -> Path:
    """Absolute path, so ffmpeg can't read a name like 'data:x.mp3' as a protocol."""
    return Path(path).expanduser().resolve()


# ---------------------------------------------------------------------------
# YouTube: search and download (yt-dlp)
# ---------------------------------------------------------------------------
def ytdlp_base(for_download: bool = False) -> list[str]:
    """yt-dlp with no config files (a yt-dlp.conf can contain --exec), and told
    exactly which ffmpeg and deno to use, so nothing depends on PATH."""
    cmd = [tool("yt-dlp"), "--ignore-config"]
    if for_download:
        cmd += ["--ffmpeg-location", tool("ffmpeg"),
                "--no-js-runtimes", "--js-runtimes", f"deno:{tool('deno')}"]
    return cmd


@dataclass(frozen=True)
class SearchResult:
    video_id: str
    title: str
    channel: str
    duration: str

    @property
    def url(self) -> str:
        return watch_url(self.video_id)


def parse_search_output(text: str) -> list[SearchResult]:
    """Parse lines of 'id<TAB>title<TAB>channel<TAB>duration' from yt-dlp."""
    results = []
    for line in text.splitlines():
        parts = line.rstrip("\r").split("\t")
        if len(parts) != 4 or not VIDEO_ID_RE.match(parts[0]):
            continue
        video_id, title, channel, duration = (p.strip() for p in parts)
        results.append(SearchResult(
            video_id,
            title if title and title != "NA" else "(untitled)",
            channel if channel != "NA" else "",
            duration if duration != "NA" else "",
        ))
    return results


def search_youtube(query: str, count: int = 5) -> list[SearchResult]:
    query = " ".join(query.split())
    if not query:
        raise RingtoneError("Type a song name to search for.")
    if len(query) > 200:
        raise RingtoneError("That search is too long. Try just the song and artist.")
    check_tools("yt-dlp")
    cmd = ytdlp_base() + [
        "--flat-playlist", "--no-warnings",
        "--print", "%(id)s\t%(title)s\t%(channel)s\t%(duration_string)s",
        "--", f"ytsearch{count}:{query}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    results = parse_search_output(result.stdout)
    if not results:
        if result.returncode != 0:
            raise RingtoneError("YouTube search didn't work. Check your internet connection, "
                                "or update yt-dlp with:  brew upgrade yt-dlp")
        raise RingtoneError(f"Nothing found for “{query}”.")
    return results


ProgressFn = Callable[[dict], None]
_PROGRESS_RE = re.compile(r"^coda-progress\s+([\d.]+)%")
_ITEM_RE = re.compile(r"Downloading item (\d+) of (\d+)")


def download_audio(url: str, out_dir: Path, whole_playlist: Optional[bool] = None,
                   first_only: bool = False,
                   on_progress: Optional[ProgressFn] = None) -> list[Path]:
    """Download a video's (or playlist's) audio as MP3. Returns the MP3 paths.

    whole_playlist=None means: whole playlist for playlist links, just the one
    video for a video link. first_only limits a playlist to its first item.
    on_progress, if given, gets {"percent": float, "item": int, "items": int};
    otherwise yt-dlp's own output goes straight to the terminal.
    """
    if not is_url(url):
        raise RingtoneError("Only YouTube links (youtube.com or youtu.be) can be downloaded.")
    check_tools("yt-dlp", "deno", "ffmpeg", "ffprobe")
    out_dir = safe_path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if whole_playlist is None:
        whole_playlist = is_playlist_only_url(url)
    items = "1:1" if first_only else f"1:{MAX_PLAYLIST_ITEMS}"

    with tempfile.TemporaryDirectory() as tmp:
        paths_file = Path(tmp) / "paths.txt"
        cmd = ytdlp_base(for_download=True) + [
            "--extract-audio", "--audio-format", "mp3", "--audio-quality", "0",
            "--yes-playlist" if whole_playlist else "--no-playlist",
            "--playlist-items", items,
            "--max-filesize", MAX_FILESIZE,
            "--match-filters", f"duration < {MAX_DURATION_SECONDS}",
            "--ignore-errors",
            "--no-overwrites",
            "--windows-filenames",
            "--paths", str(out_dir),
            "--output", "%(title)s.%(ext)s",
            "--print-to-file", "after_move:filepath", str(paths_file),
        ]
        if on_progress is None:
            result = subprocess.run(cmd + ["--", url])
            returncode, errors = result.returncode, ""
        else:
            cmd += ["--newline", "--progress-template",
                    "download:coda-progress %(progress._percent_str)s"]
            returncode, errors = _run_with_progress(cmd + ["--", url], on_progress)

        paths: list[Path] = []
        if paths_file.exists():
            for line in paths_file.read_text(encoding="utf-8").splitlines():
                p = Path(line.strip())
                if line.strip() and p.is_file() and p not in paths:
                    paths.append(p)

    if not paths:
        if "does not pass filter" in errors or "File is larger than max-filesize" in errors:
            raise RingtoneError("That video is too long or too big. "
                                "Videos under 15 minutes and 50 MB only.")
        if "HTTP Error 403" in errors:
            raise RingtoneError("YouTube refused the download. Update yt-dlp with:  "
                                "brew upgrade yt-dlp")
        raise RingtoneError("Nothing was downloaded. Check the link, and if YouTube changed "
                            "something, update yt-dlp with:  brew upgrade yt-dlp")
    return paths


def _run_with_progress(cmd: list[str], on_progress: ProgressFn) -> tuple[int, str]:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    item, items, tail = 1, 1, []
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        m = _ITEM_RE.search(line)
        if m:
            item, items = int(m.group(1)), int(m.group(2))
            on_progress({"percent": 0.0, "item": item, "items": items})
            continue
        m = _PROGRESS_RE.match(line)
        if m:
            on_progress({"percent": float(m.group(1)), "item": item, "items": items})
        elif line:
            tail = (tail + [line])[-40:]
    return proc.wait(), "\n".join(tail)


# ---------------------------------------------------------------------------
# Reading audio
# ---------------------------------------------------------------------------
FFPROBE_ARGS = ["-v", "error", "-protocol_whitelist", "file"]
FFMPEG_ARGS = ["-hide_banner", "-nostdin", "-protocol_whitelist", "file"]


def ffprobe_cmd() -> list[str]:
    return [tool("ffprobe")] + FFPROBE_ARGS


def ffmpeg_cmd() -> list[str]:
    return [tool("ffmpeg")] + FFMPEG_ARGS


def get_duration(song: Path) -> float:
    """Return the song length in seconds, using ffprobe."""
    song = safe_path(song)
    result = subprocess.run(
        ffprobe_cmd() + ["-show_entries", "format=duration",
                   "-of", "default=noprint_wrappers=1:nokey=1", str(song)],
        capture_output=True, text=True,
    )
    text = result.stdout.strip()
    if result.returncode != 0 or not text or text == "N/A":
        detail = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "unknown error"
        raise RingtoneError(
            f"Couldn't read '{song.name}' as audio ({detail}). "
            "Protected Apple Music files (.m4p) can't be used.")
    try:
        duration = float(text)
    except ValueError:
        raise RingtoneError(f"Couldn't read the length of '{song.name}'.")
    if not math.isfinite(duration) or duration <= 0:
        raise RingtoneError(f"'{song.name}' seems to be empty.")
    return duration


def parse_time(text: str) -> float:
    """Turn '75', '75.5', '1:15' or '0:01:15' into seconds."""
    text = text.strip()
    if not text:
        raise ValueError("empty time")
    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError(f"not a time: {text!r}")
    seconds = 0.0
    for part in parts:
        value = float(part)
        if not math.isfinite(value) or value < 0:
            raise ValueError("time must be a positive number")
        seconds = seconds * 60 + value
    return seconds


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    return f"{int(m)}:{s:04.1f}"


def fmt_clock(seconds: float) -> str:
    """m:ss, no tenths (for headlines and footnotes)."""
    total = int(round(max(0.0, seconds)))
    return f"{total // 60}:{total % 60:02d}"


# ---------------------------------------------------------------------------
# Loudness ("Find the chorus")
# ---------------------------------------------------------------------------
_PTS_RE = re.compile(r"pts_time:([\d.]+)")
_LOUD_RE = re.compile(r"lavfi\.r128\.M=(-?[\d.]+|-inf|nan)")


def measure_loudness(song: Path) -> list[float]:
    """Per-second loudness of the whole song, in LUFS (one value per second).

    Uses ffmpeg's ebur128 filter (K-weighted, so it follows what people hear).
    Its momentary readings come 10 times a second; each second is the energy
    average of its readings, turned back into dB.
    """
    song = safe_path(song)
    cmd = ffmpeg_cmd() + ["-nostats", "-i", str(song), "-vn",
                    "-af", "ebur128=metadata=1,ametadata=mode=print:key=lavfi.r128.M:file=-",
                    "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RingtoneError(f"Couldn't measure the loudness of '{song.name}'.")
    return parse_loudness_output(result.stdout)


def parse_loudness_output(text: str) -> list[float]:
    energy: dict[int, list[float]] = {}
    second = None
    for line in text.splitlines():
        m = _PTS_RE.search(line)
        if m:
            second = int(float(m.group(1)))
            continue
        m = _LOUD_RE.search(line)
        if m and second is not None:
            try:
                db = float(m.group(1))
            except ValueError:
                db = FLOOR_DB
            if not math.isfinite(db):
                db = FLOOR_DB
            energy.setdefault(second, []).append(db_to_energy(max(db, FLOOR_DB)))
    if not energy:
        return []
    levels = []
    for s in range(max(energy) + 1):
        values = energy.get(s)
        levels.append(energy_to_db(sum(values) / len(values)) if values else FLOOR_DB)
    return levels


def db_to_energy(db: float) -> float:
    return 10 ** (db / 10)


def energy_to_db(energy: float) -> float:
    return FLOOR_DB if energy <= 0 else max(FLOOR_DB, 10 * math.log10(energy))


def find_loudest_start(levels: list[float], clip_seconds: float,
                       silence_db: float = SILENCE_DB) -> float:
    """Start (in seconds) of the loudest stretch of clip_seconds, skipping
    silence at the very start and end of the song."""
    n = len(levels)
    width = max(1, int(round(clip_seconds)))
    if n <= width:
        return 0.0
    audible = [i for i, db in enumerate(levels) if db > silence_db]
    if not audible:
        return 0.0
    first, last = audible[0], audible[-1]
    if last + 1 - first < width:
        return float(max(0, min(first, n - width)))

    energy = [db_to_energy(db) for db in levels]
    window = sum(energy[first:first + width])
    best_sum, best_start = window, first
    for start in range(first + 1, last + 2 - width):
        window += energy[start + width - 1] - energy[start - 1]
        if window > best_sum + 1e-12:
            best_sum, best_start = window, start
    return float(best_start)


def window_loudness(levels: list[float], start: float, length: float) -> float:
    """Average loudness (LUFS) of levels[start : start+length]."""
    a = max(0, int(start))
    b = min(len(levels), max(a + 1, int(round(start + length))))
    chunk = levels[a:b]
    if not chunk:
        return FLOOR_DB
    return energy_to_db(sum(db_to_energy(d) for d in chunk) / len(chunk))


# ---------------------------------------------------------------------------
# Cutting the clip
# ---------------------------------------------------------------------------
@dataclass
class ClipPlan:
    source: Path
    song_length: float
    start: float
    length: float
    mode: Mode = DEFAULT_MODE

    @property
    def end(self) -> float:
        return self.start + self.length


def plan_clip(source: Path, song_length: float, start: float,
              mode: Mode = DEFAULT_MODE) -> ClipPlan:
    """Build a clip plan, moving the start back if the clip would run past the end."""
    if not math.isfinite(start):
        start = 0.0
    length = min(mode.seconds, song_length)
    latest_start = max(0.0, song_length - length)
    start = min(max(0.0, start), latest_start)
    return ClipPlan(source, song_length, round(start, 2), round(length, 2), mode)


def render_clip(plan: ClipPlan, out_file: Path) -> Path:
    """Cut the clip, add the mode's fades, and save it as AAC in an MP4 container."""
    source = safe_path(plan.source)
    out_file = safe_path(out_file)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    fade_in = min(plan.mode.fade_in, plan.length / 2)
    fade_out = min(plan.mode.fade_out, plan.length / 2)
    fade_out_start = max(0.0, plan.length - fade_out)
    fades = (f"afade=t=in:st=0:d={fade_in},"
             f"afade=t=out:st={fade_out_start}:d={fade_out}")
    cmd = ffmpeg_cmd() + [
        "-loglevel", "error", "-y",
        "-ss", str(plan.start), "-t", str(plan.length), "-i", str(source),
        "-vn", "-af", fades,
        "-c:a", "aac", "-b:a", AUDIO_BITRATE,
        "-f", "mp4",
        str(out_file),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not out_file.exists() or out_file.stat().st_size == 0:
        raise RingtoneError(f"ffmpeg couldn't make the clip:\n{result.stderr.strip()}")
    return out_file


def default_out_dir() -> Path:
    """iCloud Drive/Ringtones on a Mac with iCloud Drive; otherwise a local folder
    (~/Music/Coda/Ringtones in the app, ./Ringtones from source)."""
    if ICLOUD_DRIVE.is_dir():
        return ICLOUD_RINGTONES
    return paths.LOCAL_RINGTONES


def unique_path(path: Path) -> Path:
    """Don't overwrite: 'Song (ringtone).m4a' -> 'Song (ringtone) 2.m4a' ..."""
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem} {n}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def output_path_for(source: Path, out_dir: Path, mode: Mode = DEFAULT_MODE) -> Path:
    return unique_path(out_dir / f"{source.stem} ({mode.suffix}).m4a")


def songs_in_folder(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS)


# ---------------------------------------------------------------------------
# Playback
# ---------------------------------------------------------------------------
AFPLAY = Path("/usr/bin/afplay")       # built into macOS
OPEN = Path("/usr/bin/open")


def find_player() -> Optional[list[str]]:
    if AFPLAY.exists():
        return [str(AFPLAY)]
    ffplay = shutil.which("ffplay")
    if ffplay:
        return [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet"]
    return None


def start_player(audio: Path) -> subprocess.Popen:
    player = find_player()
    if player is None:
        raise RingtoneError("No audio player found. Install ffmpeg for ffplay, or use a Mac.")
    return subprocess.Popen(player + [str(safe_path(audio))],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# Sending to the iPhone
# ---------------------------------------------------------------------------
def is_in_icloud(path: Path) -> bool:
    try:
        path.resolve().relative_to(ICLOUD_DRIVE.resolve())
        return True
    except ValueError:
        return False


def copy_to_icloud(tone: Path) -> Path:
    if not ICLOUD_DRIVE.is_dir():
        raise RingtoneError("iCloud Drive isn't set up on this Mac "
                            "(System Settings › Apple Account › iCloud › iCloud Drive).")
    if is_in_icloud(tone):
        return tone
    target = unique_path(ICLOUD_RINGTONES / tone.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tone, target)
    return target


def make_m4r(tone: Path) -> Path:
    """Finder only accepts ringtones with the .m4r extension (same audio inside)."""
    target = unique_path(tone.with_suffix(".m4r"))
    shutil.copy2(tone, target)
    return target


def reveal_in_finder(path: Path) -> None:
    if OPEN.exists():
        subprocess.run([str(OPEN), "-R", str(safe_path(path))])


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if OPEN.exists():
        subprocess.run([str(OPEN), str(safe_path(path))])
