# PyInstaller recipe for Coda.app — run by scripts/build_dmg.sh (not by hand).
# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is provided by PyInstaller)
VERSION = (ROOT / "VERSION").read_text().strip()
BUILD = ROOT / "build"

a = Analysis(  # noqa: F821
    [str(ROOT / "ringtone.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "coda" / "web"), "coda/web"),      # page, styles, script, fonts + OFL
        (str(ROOT / "VERSION"), "."),
        (str(BUILD / "credits"), "credits"),           # generated licences for the Colophon
    ],
    hiddenimports=["webview.platforms.cocoa", "certifi"],
    excludes=["tkinter", "PIL", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Coda",
    console=False,
    target_arch="arm64",
    codesign_identity=None,      # build_dmg.sh signs everything afterwards
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Coda", upx=False)  # noqa: F821

app = BUNDLE(  # noqa: F821
    coll,
    name="Coda.app",
    icon=str(BUILD / "art" / "Coda.icns"),
    bundle_identifier="com.klade10.coda",
    version=VERSION,
    info_plist={
        "CFBundleName": "Coda",
        "CFBundleDisplayName": "Coda",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "14.0",
        "LSArchitecturePriority": ["arm64"],
        "LSApplicationCategoryType": "public.app-category.music",
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "© 2026 Prithvi Kunder. All rights reserved. Includes FFmpeg (GPL v3), Deno and yt-dlp; see Colophon.",
    },
)
