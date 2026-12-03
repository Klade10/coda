"""Keep YouTube support fresh: update the yt-dlp that Coda uses.

The new copy is trusted only after every one of these passes:
  1. SHA2-256SUMS.sig is a valid signature by yt-dlp's release key
     (embedded in the app, fingerprint pinned)  ->  the checksum list is genuine
  2. the downloaded yt-dlp_macos matches its SHA-256 in that list
  3. it's ad-hoc signed, then actually runs and reports the expected version
Only then is it moved into ~/Library/Application Support/Coda/bin. The copy
it replaces is kept as yt-dlp.prev. Nothing is ever written inside Coda.app.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from coda import paths, pgp, ytdlp_key

API_LATEST = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
DOWNLOAD = "https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/{name}"
ASSET = "yt-dlp_macos"
MAX_BINARY = 150 * 1024 * 1024
MAX_SMALL = 1024 * 1024
TAG_RE = re.compile(r"^\d{4}\.\d{2}\.\d{2}(\.\d+)?$")
USER_AGENT = "Coda (yt-dlp updater)"


class UpdateError(Exception):
    """A problem we can explain in plain words."""


# ------------------------------------------------------------------ helpers
def version_tuple(v: str) -> tuple[int, ...]:
    v = v.strip()
    if not TAG_RE.match(v):
        raise UpdateError(f"Unexpected yt-dlp version “{v}”.")
    return tuple(int(x) for x in v.split("."))


def parse_sums(text: str, name: str = ASSET) -> str:
    """SHA-256 for `name` from a SHA2-256SUMS file."""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            return parts[0]
    raise UpdateError(f"{name} isn't listed in the checksum file.")


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch(url: str, limit: int = MAX_SMALL, to: Optional[Path] = None) -> bytes:
    """HTTPS GET with a size limit. Writes to `to` (returns b"") or returns bytes."""
    if not url.startswith("https://"):
        raise UpdateError("Refusing a non-HTTPS download.")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/octet-stream, */*"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=_ssl_context()) as r:
            if to is None:
                data = r.read(limit + 1)
                if len(data) > limit:
                    raise UpdateError("Download was bigger than expected.")
                return data
            total = 0
            with open(to, "wb") as f:
                while chunk := r.read(1 << 20):
                    total += len(chunk)
                    if total > limit:
                        raise UpdateError("Download was bigger than expected.")
                    f.write(chunk)
            return b""
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError(f"Couldn't reach GitHub ({e.__class__.__name__}). "
                          "Check your internet connection.") from e


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_version(binary: Path) -> str:
    r = subprocess.run([str(binary), "--ignore-config", "--version"],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise UpdateError("The new yt-dlp didn't start.")
    return r.stdout.strip()


def adhoc_sign(binary: Path) -> None:
    r = subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(binary)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise UpdateError("Couldn't sign the new yt-dlp: " + r.stderr.strip())


# ------------------------------------------------------------------ status
def current() -> dict:
    """Which yt-dlp Coda uses right now, and where it came from."""
    path = paths.tool("yt-dlp")
    version = None
    if path:
        try:
            version = run_version(Path(path))
        except Exception:
            version = None
    return {"version": version, "source": paths.tool_source(path),
            "has_update": (paths.SUPPORT_BIN / "yt-dlp").exists()}


def latest_tag() -> str:
    data = json.loads(fetch(API_LATEST))
    tag = str(data.get("tag_name", ""))
    version_tuple(tag)
    return tag


# ------------------------------------------------------------------ update
def install_verified(candidate: Path, expected_sha: str, expected_version: str,
                     bin_dir: Path = None) -> Path:
    """Steps 2–3 and the swap. `candidate` must already be in bin_dir."""
    bin_dir = bin_dir or paths.SUPPORT_BIN
    if sha256_file(candidate) != expected_sha:
        candidate.unlink(missing_ok=True)
        raise UpdateError("The download didn't match yt-dlp's published checksum, "
                          "so it was thrown away.")
    os.chmod(candidate, 0o755)
    adhoc_sign(candidate)
    got = run_version(candidate)
    if got != expected_version:
        candidate.unlink(missing_ok=True)
        raise UpdateError(f"The new yt-dlp reported version {got}, expected {expected_version}.")
    live, prev = bin_dir / "yt-dlp", bin_dir / "yt-dlp.prev"
    if live.exists():
        os.replace(live, prev)
    os.replace(candidate, live)
    (bin_dir / "yt-dlp.json").write_text(json.dumps(
        {"version": expected_version, "sha256": expected_sha,
         "signed_by": ytdlp_key.FINGERPRINT, "installed": int(time.time())}))
    return live


def update(progress: Callable[[str], None] = lambda s: None, force: bool = False) -> dict:
    """Check for, verify and install a newer yt-dlp. Returns what happened."""
    now = current()
    progress("Asking GitHub for the latest yt-dlp…")
    tag = latest_tag()
    if now["version"] and not force:
        try:
            if version_tuple(now["version"]) >= version_tuple(tag):
                return {"status": "current", "version": now["version"]}
        except UpdateError:
            pass

    progress(f"Checking the signature of yt-dlp {tag}…")
    sums = fetch(DOWNLOAD.format(tag=tag, name="SHA2-256SUMS"))
    sig = fetch(DOWNLOAD.format(tag=tag, name="SHA2-256SUMS.sig"))
    try:
        pgp.verify_detached(sums, sig, ytdlp_key.PUBLIC_KEY, ytdlp_key.FINGERPRINT)
    except pgp.SignatureError as e:
        raise UpdateError(f"yt-dlp's checksum file failed its signature check ({e}). "
                          "Nothing was changed.") from e
    expected = parse_sums(sums.decode("utf-8", "replace"))

    paths.SUPPORT_BIN.mkdir(parents=True, exist_ok=True)
    candidate = paths.SUPPORT_BIN / ".yt-dlp.download"
    candidate.unlink(missing_ok=True)
    progress(f"Downloading yt-dlp {tag}…")
    try:
        fetch(DOWNLOAD.format(tag=tag, name=ASSET), limit=MAX_BINARY, to=candidate)
        progress("Verifying…")
        install_verified(candidate, expected, tag)
    finally:
        candidate.unlink(missing_ok=True)
    return {"status": "updated", "version": tag, "previous": now["version"]}


def reset() -> dict:
    """Go back to the yt-dlp bundled with the app."""
    for name in ("yt-dlp", "yt-dlp.prev", "yt-dlp.json", ".yt-dlp.download"):
        (paths.SUPPORT_BIN / name).unlink(missing_ok=True)
    return current()
