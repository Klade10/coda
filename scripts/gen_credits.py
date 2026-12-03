"""Write build/credits/credits.json + licences/*.txt for the Colophon page.

Run by scripts/build_dmg.sh with the build venv's Python, after the tools are
downloaded and verified:

    python scripts/gen_credits.py <tools.lock> <tools-bin-dir> <downloaded-licences-dir> <out-dir>
"""

from __future__ import annotations

import importlib.metadata as md
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# In the build venv but NOT shipped inside Coda.app
BUILD_ONLY = {"pip", "setuptools", "wheel", "pillow", "pyinstaller", "pyinstaller-hooks-contrib",
              "altgraph", "macholib", "packaging"}


def read_lock(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def licence_label(dist: md.Distribution) -> str:
    meta = dist.metadata
    expr = meta.get("License-Expression")
    if expr:
        return expr
    short = (meta.get("License") or "").strip()
    if short and len(short) < 60 and "\n" not in short:
        return short
    for c in meta.get_all("Classifier") or []:
        if c.startswith("License :: OSI Approved :: "):
            return c.rsplit(" :: ", 1)[1].replace(" License", "")
    return "see licence text"


def licence_files(dist: md.Distribution) -> list[Path]:
    found = []
    for f in dist.files or []:
        name = f.name.upper()
        if name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")) or "/licenses/" in str(f).lower():
            p = Path(dist.locate_file(f))
            if p.is_file():
                found.append(p)
    return found


def main() -> int:
    lock_path, bin_dir, lic_dl, out = map(Path, sys.argv[1:5])
    lock = read_lock(lock_path)
    lic_dir = out / "licences"
    if out.exists():
        shutil.rmtree(out)
    lic_dir.mkdir(parents=True)
    comps = []

    def add(cid, name, version, licence, source, texts, source_label="source", note=""):
        files = [Path(t) for t in texts if Path(t).is_file()]
        rel = None
        if files:
            target = lic_dir / f"{cid}.txt"
            with open(target, "w", encoding="utf-8") as fh:
                for i, f in enumerate(files):
                    if i:
                        fh.write("\n\n" + "-" * 72 + "\n\n")
                    if len(files) > 1:
                        fh.write(f"[{f.name}]\n\n")
                    fh.write(f.read_text(encoding="utf-8", errors="replace"))
            rel = f"licences/{target.name}"
        comps.append({"id": cid, "name": name, "version": version, "licence": licence,
                      "source": source, "source_label": source_label,
                      "licence_file": rel, "note": note})

    version = (ROOT / "VERSION").read_text().strip()
    add("coda", "Coda", version, "© 2026 Prithvi Kunder. All rights reserved.", "https://github.com/Klade10/coda", [],
        source_label="github.com/Klade10/coda")

    # --- bundled command-line tools ------------------------------------------------
    ffmpeg = bin_dir / "ffmpeg"
    licence_output = subprocess.run([str(ffmpeg), "-hide_banner", "-L"], capture_output=True,
                                    text=True, check=True).stdout.strip()
    version_line = subprocess.run([str(ffmpeg), "-hide_banner", "-version"], capture_output=True,
                                  text=True, check=True).stdout
    configuration = next((ln for ln in version_line.splitlines()
                          if ln.startswith("configuration:")), "")
    (lic_dir / "ffmpeg-L.txt").write_text(licence_output + "\n\n" + version_line)
    add("ffmpeg", "FFmpeg (ffmpeg, ffprobe)", lock["FFMPEG_VERSION"], "GPL-3.0-or-later",
        lock["FFMPEG_SOURCE"], [lic_dl / "gpl-3.0.txt"], source_label="ffmpeg-9.1.tar.xz")
    add("deno", "Deno", lock["DENO_VERSION"], lock["DENO_LICENCE"], lock["DENO_SOURCE"],
        [lic_dl / "deno-LICENSE.md"], source_label="github.com/denoland/deno")
    add("yt-dlp", "yt-dlp", lock["YTDLP_VERSION"], lock["YTDLP_LICENCE"], lock["YTDLP_SOURCE"],
        [lic_dl / "yt-dlp-LICENSE"], source_label="github.com/yt-dlp/yt-dlp",
        note="Can be updated from inside Coda; updates are signature-checked.")

    # --- Python and the Python packages inside the app -----------------------------
    py_licence = Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt"
    add("python", "Python", sys.version.split()[0], "PSF-2.0",
        f"https://www.python.org/downloads/release/python-{sys.version_info.major}{sys.version_info.minor}{sys.version_info.micro}/",
        [py_licence], source_label="python.org")
    shipped = []
    for dist in md.distributions():
        name = dist.metadata["Name"]
        if not name or norm(name) in BUILD_ONLY:
            continue
        shipped.append(dist)
    for dist in sorted(shipped, key=lambda d: norm(d.metadata["Name"])):
        name = dist.metadata["Name"]
        url = dist.metadata.get("Home-page") or ""
        for u in dist.metadata.get_all("Project-URL") or []:
            label, _, link = u.partition(",")
            if label.strip().lower() in ("source", "source code", "repository", "homepage", "home"):
                url = link.strip()
                break
        url = url or f"https://pypi.org/project/{name}/{dist.version}/"
        add(norm(name), name, dist.version, licence_label(dist), url, licence_files(dist),
            source_label="project page")
    pyi = md.distribution("pyinstaller")
    add("pyinstaller", "PyInstaller bootloader", pyi.version,
        "GPL-2.0-or-later with bootloader exception", "https://github.com/pyinstaller/pyinstaller",
        licence_files(pyi), source_label="github.com/pyinstaller/pyinstaller")

    # --- fonts -----------------------------------------------------------------------
    fonts = ROOT / "coda" / "web" / "fonts"
    add("fraunces", "Fraunces (font)", "", "OFL-1.1", "https://github.com/undercasetype/Fraunces",
        [fonts / "Fraunces-OFL.txt"], source_label="github.com/undercasetype/Fraunces")
    add("inter", "Inter (font)", "", "OFL-1.1", "https://github.com/rsms/inter",
        [fonts / "Inter-OFL.txt"], source_label="github.com/rsms/inter")

    data = {
        "copyright": "© 2026 Prithvi Kunder. All rights reserved.",
        "components": comps,
        "ffmpeg": {
            "version": lock["FFMPEG_VERSION"],
            "builder": lock["FFMPEG_BUILDER"],
            "licence": lock["FFMPEG_LICENCE"],
            "licence_output": licence_output,
            "configuration": configuration,
            "source": lock["FFMPEG_SOURCE"],
            "build_scripts": lock["FFMPEG_BUILD_SCRIPTS"],
            "build_scripts_commit": lock["FFMPEG_BUILD_SCRIPTS_COMMIT"],
            "build_info": lock["FFMPEG_BUILD_INFO"],
            "gpl_url": lock["GPL3_URL"],
        },
    }
    (out / "credits.json").write_text(json.dumps(data, indent=2))
    print(f"credits: {len(comps)} components -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
