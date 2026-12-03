#!/usr/bin/env python3
"""
ringtone.py — YouTube song → trimmed clip → iPhone ringtone, alarm or text tone.

With no arguments (or --ui) it opens Coda, the desktop window.
With arguments it runs on the command line:

  python3 ringtone.py "https://youtu.be/VIDEO_ID"           # download, then trim
  python3 ringtone.py --search "artist song"                # search YouTube by name
  python3 ringtone.py "Song.mp3"                            # a song you already have
  python3 ringtone.py "Song.mp3" --auto --yes               # loudest 29 s, no questions
  python3 ringtone.py "Song.mp3" --mode text --start 1:15   # 5-second text tone
  python3 ringtone.py URL --download-only                   # just get the MP3s
  python3 ringtone.py --menu                                # step-by-step text menu

All the real work lives in coda/core.py. Your original songs are never changed.
"""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.exit(
        "Coda needs Python 3.11 or newer, but this is Python "
        f"{sys.version_info.major}.{sys.version_info.minor}.\n"
        "  • Easiest: download the ready-made app from "
        "https://github.com/Klade10/coda/releases\n"
        "  • Or install Python 3.13 from https://www.python.org/downloads/macos/ ,\n"
        "    then set up again:  python3.13 -m venv .venv && "
        ".venv/bin/pip install -r requirements.txt")

import argparse  # noqa: E402
import json  # noqa: E402
import shlex  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Optional  # noqa: E402

from coda import core, paths  # noqa: E402
from coda.core import RingtoneError, fmt_time, parse_time  # noqa: E402

# ---------------------------------------------------------------------------
# Small prompt helpers
# ---------------------------------------------------------------------------


def ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError:            # input closed (e.g. piped) — treat as quit
        return "q"


def ask_yes_no(prompt: str, default: bool) -> bool:
    hint = "[Y/n]" if default else "[y/N]"
    answer = ask(f"{prompt} {hint} ").strip().lower()
    if answer == "q":
        return False
    return default if not answer else answer.startswith("y")


def ask_choice(prompt: str, options: list[str], default: int = 1) -> Optional[int]:
    """Show a numbered list; return the 1-based choice, or None for quit."""
    for i, option in enumerate(options, 1):
        print(f"  {i}) {option}")
    while True:
        answer = ask(f"{prompt} [{default}]: ").strip().lower()
        if answer in ("q", "quit", "exit"):
            return None
        if not answer:
            return default
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer)
        print(f"  Type a number from 1 to {len(options)}, or q to quit.")


def clean_path_input(text: str) -> Path:
    """Accept paths typed, pasted, or dragged into Terminal (quotes / '\\ ' escapes)."""
    text = text.strip()
    try:
        parts = shlex.split(text)
        if len(parts) == 1:
            text = parts[0]
    except ValueError:
        text = text.strip("'\"")
    return Path(text).expanduser()


# ---------------------------------------------------------------------------
# Step 2 — Trim (interactive picker)
# ---------------------------------------------------------------------------
TRIM_HELP = """
  Commands:
    <time>    jump to a start time, e.g. 75 or 1:15
    +N / -N   move the start later / earlier by N seconds, e.g. +5 or -2.5
    a         jump to the loudest part (the chorus, usually)
    p         preview the clip (or just press Enter)
    s         save it
    q         quit without saving
"""


def preview(plan: core.ClipPlan) -> None:
    """Render the exact clip to a temp file and play it. Ctrl+C stops playback."""
    with tempfile.TemporaryDirectory() as tmp:
        clip = core.render_clip(plan, Path(tmp) / "preview.m4a")
        print(f"  ▶ Playing {fmt_time(plan.start)} → {fmt_time(plan.end)}  (Ctrl+C to stop)")
        proc = core.start_player(clip)
        try:
            proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            proc.wait()
            print("\n  ■ Stopped.")


def loudest_start(song: Path, mode: core.Mode) -> float:
    levels = core.measure_loudness(song)
    start = core.find_loudest_start(levels, mode.seconds)
    lufs = core.window_loudness(levels, start, mode.seconds)
    print(f"  ✦ Loudest passage found at {core.fmt_clock(start)}, {lufs:.1f} LUFS.")
    return start


def choose_clip(source: Path, song_length: float, start: Optional[float],
                mode: core.Mode) -> Optional[core.ClipPlan]:
    """Let the user pick the clip. Returns the plan, or None if they quit."""
    print(f"\n🎵 {source.name}  —  length {fmt_time(song_length)}  —  {mode.label}, "
          f"{mode.seconds:g} s")
    if song_length <= mode.seconds:
        print(f"  Song is {mode.seconds:g} s or shorter, so the whole song will be used.")

    if start is None:
        while True:
            answer = ask("  Start at (e.g. 1:15, or a for the loudest part) [0:00]: ").strip()
            if answer.lower() == "q":
                return None
            if answer.lower() == "a":
                start = loudest_start(source, mode)
                break
            try:
                start = parse_time(answer) if answer else 0.0
                break
            except ValueError:
                print("  Please type seconds (75) or minutes:seconds (1:15).")

    plan = core.plan_clip(source, song_length, start, mode)
    if plan.start != round(start, 2):
        print(f"  (Moved start to {fmt_time(plan.start)} so the clip doesn't run past the end.)")
    print(TRIM_HELP)

    while True:
        cmd = ask(f"  Clip {fmt_time(plan.start)} → {fmt_time(plan.end)}  > ").strip().lower()
        if cmd in ("q", "quit", "exit"):
            return None
        if cmd in ("s", "save"):
            return plan
        if cmd in ("p", "play", "preview", ""):
            try:
                preview(plan)
            except RingtoneError as e:
                print(f"  ⚠ {e}")
            continue
        if cmd in ("h", "help", "?"):
            print(TRIM_HELP)
            continue
        if cmd in ("a", "auto", "chorus"):
            plan = core.plan_clip(source, song_length, loudest_start(source, mode), mode)
            continue
        try:
            new_start = plan.start + float(cmd) if cmd[0] in "+-" else parse_time(cmd)
        except (ValueError, IndexError):
            print("  Didn't get that. Type h for help.")
            continue
        new_plan = core.plan_clip(source, song_length, new_start, mode)
        if new_plan.start != round(new_start, 2):
            print(f"  (Kept within the song: start is {fmt_time(new_plan.start)}.)")
        plan = new_plan


def make_tone(song: Path, start: Optional[float], out_dir: Path, ask_user: bool,
              mode: core.Mode = core.DEFAULT_MODE, auto: bool = False) -> Optional[Path]:
    """Trim one song. Returns the saved file, or None if the user quit."""
    core.check_tools("ffmpeg", "ffprobe")
    song = core.safe_path(song)
    if not song.is_file():
        raise RingtoneError(f"File not found: {song}")
    song_length = core.get_duration(song)
    if auto:
        start = loudest_start(song, mode)

    if ask_user:
        plan = choose_clip(song, song_length, start, mode)
        if plan is None:
            return None
    else:
        plan = core.plan_clip(song, song_length, start or 0.0, mode)

    return core.render_clip(plan, core.output_path_for(song, out_dir, mode))


# Kept so older code calling make_ringtone() still works.
def make_ringtone(song: Path, start: Optional[float], out_dir: Path, ask_user: bool) -> Optional[Path]:
    return make_tone(song, start, out_dir, ask_user)


# ---------------------------------------------------------------------------
# Step 3 — Set as ringtone
# ---------------------------------------------------------------------------
PICK_HINT = {
    "ringtone": "",
    "alarm": "\n    3. Then choose it in Clock › Alarm › Sound.",
    "text": "\n    3. Then choose it in Settings › Sounds & Haptics › Text Tone.",
}

ICLOUD_STEPS = """\
  On your iPhone (iOS 26 or later):
    1. Open the Files app › iCloud Drive › Ringtones.
    2. Long-press "{name}" › Share › Use as Ringtone.{pick}
  (Give iCloud a minute to sync if it isn't there yet.)"""

USB_STEPS = """\
  With a USB cable:
    1. Plug your iPhone into this Mac and unlock it.
    2. In Finder, click your iPhone in the sidebar (under Locations).
    3. Drag "{name}" (already shown in Finder) onto the iPhone window.
    4. On the iPhone: Settings › Sounds & Haptics › pick it."""


def set_as_ringtone(tone: Path, ask_user: bool, mode: core.Mode = core.DEFAULT_MODE) -> None:
    print(f"\n📱 Step 3 — Set it as your {mode.label.lower()}")
    pick = PICK_HINT[mode.name]
    if not ask_user:
        if core.is_in_icloud(tone):
            print(ICLOUD_STEPS.format(name=tone.name, pick=pick))
        else:
            print("  Run without --yes to copy it to iCloud Drive or prepare it for a USB "
                  "cable,\n  or AirDrop it to your iPhone and choose Use as Ringtone.")
        return

    while True:
        choice = ask_choice("  How do you want to get it onto your iPhone?", [
            "Through iCloud Drive (Files app on the iPhone)",
            "With a USB cable (Finder on this Mac)",
            "Show the file in Finder",
            "Done",
        ], default=1)
        try:
            if choice == 1:
                target = core.copy_to_icloud(tone)
                if target != tone:
                    print(f"  ✔ Copied to {target}")
                print(ICLOUD_STEPS.format(name=target.name, pick=pick))
            elif choice == 2:
                m4r = core.make_m4r(tone)
                core.reveal_in_finder(m4r)
                print(f"  ✔ Made {m4r.name}")
                print(USB_STEPS.format(name=m4r.name))
            elif choice == 3:
                core.reveal_in_finder(tone)
                continue
        except (RingtoneError, OSError) as e:
            print(f"  ⚠ {e}")
            continue
        return


# ---------------------------------------------------------------------------
# Step 1 — Get the song
# ---------------------------------------------------------------------------
def pick_song(songs: list[Path]) -> Optional[Path]:
    if len(songs) == 1:
        return songs[0]
    print("\nWhich song should become the tone?")
    choice = ask_choice("  Song number", [s.name for s in songs], default=1)
    return None if choice is None else songs[choice - 1]


def pick_search_result(query: str, ask_user: bool) -> Optional[str]:
    print(f"\n🔎 Searching YouTube for “{query}” …")
    results = core.search_youtube(query)
    if not ask_user:
        r = results[0]
        print(f"  Using: {r.title} — {r.channel} ({r.duration})")
        return r.url
    choice = ask_choice("  Which one?", [
        f"{r.title} — {r.channel}" + (f" ({r.duration})" if r.duration else "") for r in results
    ], default=1)
    return None if choice is None else results[choice - 1].url


def download(url: str, download_dir: Path, whole_playlist: Optional[bool],
             ask_user: bool) -> list[Path]:
    print(f"\n⬇ Downloading into {download_dir} …\n", flush=True)
    return core.download_audio(url, download_dir, whole_playlist, first_only=not ask_user)


def get_songs(args: argparse.Namespace, download_dir: Path,
              ask_user: bool) -> tuple[list[Path], bool]:
    """Step 1. Returns (songs, download_only_chosen_from_menu)."""
    source = args.source
    whole_playlist = args.playlist
    download_only = False

    if args.search:
        url = pick_search_result(args.search, ask_user)
        return ([] if url is None else download(url, download_dir, False, ask_user)), False

    if source is None:
        print("🎶 Ringtone maker\n\nStep 1 — Get the song")
        choice = ask_choice("  What do you want to do?", [
            "Download a song from YouTube, then make a tone",
            "Search YouTube by song name, then make a tone",
            "Make a tone from a song on this computer",
            "Just download songs from YouTube (MP3)",
        ], default=1)
        if choice is None:
            return [], False
        download_only = choice == 4
        if choice == 2:
            query = ask("  Song and artist: ").strip()
            if not query or query.lower() == "q":
                return [], False
            url = pick_search_result(query, ask_user)
            return ([] if url is None else download(url, download_dir, False, ask_user)), False
        if choice in (1, 4):
            source = ask("  Paste the YouTube video or playlist link: ").strip()
        else:
            source = ask("  Song file (you can drag it into this window): ").strip()
        if not source or source.lower() == "q":
            return [], False

    if source.lower().startswith(("http://", "https://")) or core.is_url(source):
        if not core.is_url(source):
            raise RingtoneError("Only YouTube links (youtube.com or youtu.be) are supported.")
        if (whole_playlist is None and ask_user and core.has_playlist(source)
                and not core.is_playlist_only_url(source)):
            whole_playlist = ask_yes_no(
                "  This video is part of a playlist. Download the whole playlist?", default=False)
        return download(source, download_dir, whole_playlist, ask_user), download_only

    song = clean_path_input(source)
    if song.is_dir():
        songs = core.songs_in_folder(song)
        if not songs:
            raise RingtoneError(f"No audio files in {song}")
        return songs, download_only
    if not song.is_file():
        raise RingtoneError(f"File not found: {song}")
    return [song], download_only


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
def run_cli(args: argparse.Namespace) -> int:
    ask_user = not args.yes
    start = parse_time(args.start) if args.start else None
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else core.default_out_dir()
    download_dir = Path(args.download_dir).expanduser()
    mode = core.get_mode(args.mode)

    songs, download_only = get_songs(args, download_dir, ask_user)
    if not songs:
        print("Nothing to do.")
        return 0

    if download_only or args.download_only:
        print(f"\n✅ Downloaded {len(songs)} song(s):")
        for s in songs:
            print(f"   {s}")
        return 0

    while True:
        song = songs[0] if not ask_user else pick_song(songs)
        if song is None:
            print("Nothing saved.")
            return 0

        print(f"\n✂️  Step 2 — Trim it to {mode.seconds:g} seconds")
        saved = make_tone(song, start, out_dir, ask_user, mode, auto=args.auto)
        if saved is None:
            print("Nothing saved.")
            return 0
        print(f"\n✅ Saved {mode.label.lower()}: {saved}")

        set_as_ringtone(saved, ask_user, mode)

        if not ask_user or len(songs) == 1:
            return 0
        if not ask_yes_no("\nMake another from these songs?", default=False):
            return 0
        start = None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download a song from YouTube (or use your own), cut the best part, "
                    "and set it as your iPhone ringtone, alarm or text tone. "
                    "Run with no arguments to open the Coda window.")
    parser.add_argument("source", nargs="?",
                        help="YouTube video/playlist link, a song file, or a folder of songs")
    parser.add_argument("--search", metavar="QUERY",
                        help="search YouTube by name, e.g. --search \"artist song\"")
    parser.add_argument("--mode", choices=list(core.MODES), default="ringtone",
                        help="ringtone (29 s), alarm (29 s, gentle fade-in) or text (5 s)")
    parser.add_argument("--start", help="start time, e.g. 75 or 1:15")
    parser.add_argument("--auto", action="store_true",
                        help="start at the loudest part of the song (usually the chorus)")
    parser.add_argument("--out-dir", help="where to save the tone "
                                          "(default: iCloud Drive/Ringtones on a Mac)")
    parser.add_argument("--download-dir", default=str(core.DEFAULT_DOWNLOAD_DIR),
                        help="where downloaded MP3s go (default: mp3_downloads next to this script)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--playlist", dest="playlist", action="store_true", default=None,
                       help="download the whole playlist the link belongs to")
    group.add_argument("--no-playlist", dest="playlist", action="store_false",
                       help="download only the one video, even if the link has a playlist")
    parser.add_argument("--download-only", action="store_true",
                        help="just download the MP3s; don't make a tone")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="don't ask anything (uses the first song/result, and --start, "
                             "--auto or 0:00)")
    parser.add_argument("--ui", action="store_true", help="open the Coda window")
    parser.add_argument("--menu", action="store_true", help="step-by-step menu in the terminal")
    parser.add_argument("--debug-ui", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--check-tools", action="store_true", help=argparse.SUPPRESS)
    return parser


def check_tools_report() -> int:
    """Print where each tool comes from and its version (used by the build's self-test)."""
    report = {"version": paths.app_version(), "frozen": paths.FROZEN, "tools": {}}
    ok = True
    for name in paths.TOOLS:
        path = paths.tool(name)
        entry = {"path": path, "source": paths.tool_source(path)}
        if path:
            flag = "-version" if name in ("ffmpeg", "ffprobe") else "--version"
            r = subprocess.run([path, flag], capture_output=True, text=True, timeout=120)
            entry["version"] = (r.stdout or r.stderr).strip().splitlines()[0] if r.returncode == 0 else None
            ok = ok and r.returncode == 0
        else:
            ok = False
        report["tools"][name] = entry
    report["ok"] = ok
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


def open_ui(args: argparse.Namespace) -> int:
    try:
        from coda.api import run_app
    except ImportError:
        print("The Coda window needs pywebview. Set it up once with:\n"
              "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt\n"
              "then run:  .venv/bin/python ringtone.py\n"
              "(Or use the terminal menu:  python3 ringtone.py --menu)", file=sys.stderr)
        return 1
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else core.default_out_dir()
    run_app(core.safe_path(args.download_dir), core.safe_path(out_dir), debug=args.debug_ui)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)

    if args.start:
        try:
            parse_time(args.start)
        except ValueError:
            parser.error("--start must look like 75 or 1:15")
    if args.source and args.search:
        parser.error("give a link/file or --search, not both")

    if args.check_tools:
        return check_tools_report()

    wants_ui = args.ui or (not argv) or args.debug_ui
    if wants_ui and not args.menu:
        return open_ui(args)

    if args.yes and not (args.source or args.search):
        parser.error("--yes needs a link, song file or --search")

    try:
        return run_cli(args)
    except RingtoneError as e:
        print(f"✖ {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
