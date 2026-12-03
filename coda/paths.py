"""Where Coda finds its tools and keeps your files.

Installed app (Coda.app, built with PyInstaller):
  tools      Coda.app/Contents/Resources/bin  (ffmpeg, ffprobe, yt-dlp, deno)
             yt-dlp updates: ~/Library/Application Support/Coda/bin (checked first)
  downloads  ~/Music/Coda/Downloads
  tones      iCloud Drive/Ringtones, or ~/Music/Coda/Ringtones without iCloud

Running from source: tools come from PATH (Homebrew), files stay in the project.
The app bundle itself is never written to.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional

FROZEN = bool(getattr(sys, "frozen", False))
PROJECT_DIR = Path(__file__).resolve().parent.parent

if FROZEN:
    # Coda.app/Contents/MacOS/Coda  ->  Coda.app/Contents
    CONTENTS = Path(sys.executable).resolve().parent.parent
    BUNDLED_BIN: Optional[Path] = CONTENTS / "Resources" / "bin"
    RESOURCES = Path(getattr(sys, "_MEIPASS", CONTENTS / "Frameworks"))
else:
    CONTENTS = None
    BUNDLED_BIN = None
    RESOURCES = PROJECT_DIR

WEB_DIR = RESOURCES / "coda" / "web"
CREDITS_DIR = RESOURCES / "credits" if FROZEN else PROJECT_DIR / "build" / "credits"

SUPPORT_DIR = Path.home() / "Library" / "Application Support" / "Coda"
SUPPORT_BIN = SUPPORT_DIR / "bin"          # only yt-dlp updates live here

ICLOUD_DRIVE = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
ICLOUD_RINGTONES = ICLOUD_DRIVE / "Ringtones"

if FROZEN:
    USER_DIR = Path.home() / "Music" / "Coda"
    DEFAULT_DOWNLOAD_DIR = USER_DIR / "Downloads"
    LOCAL_RINGTONES = USER_DIR / "Ringtones"
else:
    DEFAULT_DOWNLOAD_DIR = PROJECT_DIR / "mp3_downloads"
    LOCAL_RINGTONES = PROJECT_DIR / "Ringtones"

TOOLS = ("ffmpeg", "ffprobe", "yt-dlp", "deno")


def _runnable(p: Path) -> bool:
    return p.is_file() and os.access(p, os.X_OK)


def tool_candidates(name: str) -> list[Path]:
    """Places to look, in order (PATH comes last, via tool())."""
    places = []
    if name == "yt-dlp":
        places.append(SUPPORT_BIN / "yt-dlp")          # a verified update, if any
    if BUNDLED_BIN is not None:
        places.append(BUNDLED_BIN / name)
    return places


def tool(name: str) -> Optional[str]:
    """Absolute path of a tool: updated copy → app bundle → PATH. None if missing."""
    for p in tool_candidates(name):
        if _runnable(p):
            return str(p)
    found = shutil.which(name)
    return str(Path(found).resolve()) if found else None


def tool_source(path: Optional[str]) -> str:
    if path is None:
        return "missing"
    p = Path(path)
    if p.parent == SUPPORT_BIN:
        return "updated"
    if BUNDLED_BIN is not None and p.parent == BUNDLED_BIN.resolve():
        return "bundled"
    return "system"


def app_version() -> str:
    """Version from the single VERSION file (bundled next to the code in the app)."""
    for p in (RESOURCES / "VERSION", PROJECT_DIR / "VERSION"):
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return "0.0.0"
