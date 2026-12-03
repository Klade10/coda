"""Tool lookup, user-data folders, signature checking and the yt-dlp updater.
No network: downloads are faked, the signature test uses a saved real release."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from coda import paths, pgp, updater, ytdlp_key
from conftest import ROOT

FIXTURES = Path(__file__).parent / "fixtures"


def make_exe(p: Path, body: str = "#!/bin/sh\necho hi\n") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body)
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


# ------------------------------------------------------------------ tool lookup
def test_lookup_order_update_then_bundle_then_path(tmp_path, monkeypatch):
    support, bundle, system = tmp_path / "support", tmp_path / "bundle", tmp_path / "system"
    monkeypatch.setattr(paths, "SUPPORT_BIN", support)
    monkeypatch.setattr(paths, "BUNDLED_BIN", bundle)
    monkeypatch.setenv("PATH", str(system))
    make_exe(system / "yt-dlp")
    make_exe(system / "ffmpeg")
    assert paths.tool_source(paths.tool("yt-dlp")) == "system"
    make_exe(bundle / "yt-dlp")
    make_exe(bundle / "ffmpeg")
    assert paths.tool("yt-dlp") == str(bundle / "yt-dlp")
    assert paths.tool_source(paths.tool("ffmpeg")) == "bundled"
    make_exe(support / "yt-dlp")
    assert paths.tool("yt-dlp") == str(support / "yt-dlp")
    assert paths.tool_source(paths.tool("yt-dlp")) == "updated"
    make_exe(support / "ffmpeg")              # only yt-dlp may be overridden by an update
    assert paths.tool("ffmpeg") == str(bundle / "ffmpeg")


def test_missing_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SUPPORT_BIN", tmp_path / "s")
    monkeypatch.setattr(paths, "BUNDLED_BIN", tmp_path / "b")
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert paths.tool("deno") is None
    assert paths.tool_source(None) == "missing"


def test_not_executable_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SUPPORT_BIN", tmp_path / "s")
    monkeypatch.setattr(paths, "BUNDLED_BIN", tmp_path / "b")
    monkeypatch.setenv("PATH", "")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "ffmpeg").write_text("not runnable")
    assert paths.tool("ffmpeg") is None


def test_version_file():
    assert paths.app_version() == (ROOT / "VERSION").read_text().strip()


def test_python_version_gate_message():
    src = (ROOT / "ringtone.py").read_text()
    assert "sys.version_info < (3, 11)" in src
    assert src.index("sys.version_info < (3, 11)") < src.index("from coda import")


# ------------------------------------------------------------------ signature
def test_real_yt_dlp_signature_verifies():
    sums = (FIXTURES / "SHA2-256SUMS").read_bytes()
    sig = (FIXTURES / "SHA2-256SUMS.sig").read_bytes()
    fp = pgp.verify_detached(sums, sig, ytdlp_key.PUBLIC_KEY, ytdlp_key.FINGERPRINT)
    assert fp == ytdlp_key.FINGERPRINT


def test_tampered_checksums_fail():
    sums = bytearray((FIXTURES / "SHA2-256SUMS").read_bytes())
    sig = (FIXTURES / "SHA2-256SUMS.sig").read_bytes()
    i = sums.index(b"yt-dlp_macos") - 5                 # change one hex digit of its hash
    sums[i] = ord("0") if sums[i] != ord("0") else ord("1")
    with pytest.raises(pgp.SignatureError):
        pgp.verify_detached(bytes(sums), sig, ytdlp_key.PUBLIC_KEY, ytdlp_key.FINGERPRINT)


def test_tampered_signature_fails():
    sums = (FIXTURES / "SHA2-256SUMS").read_bytes()
    sig = bytearray((FIXTURES / "SHA2-256SUMS.sig").read_bytes())
    sig[-3] ^= 0x01                                     # inside the RSA value
    with pytest.raises(pgp.SignatureError):
        pgp.verify_detached(sums, bytes(sig), ytdlp_key.PUBLIC_KEY, ytdlp_key.FINGERPRINT)


def test_wrong_pinned_fingerprint_fails():
    sums = (FIXTURES / "SHA2-256SUMS").read_bytes()
    sig = (FIXTURES / "SHA2-256SUMS.sig").read_bytes()
    with pytest.raises(pgp.SignatureError, match="pinned"):
        pgp.verify_detached(sums, sig, ytdlp_key.PUBLIC_KEY, "0" * 40)


def test_pin_matches_tools_lock():
    lock = (ROOT / "scripts" / "tools.lock").read_text()
    assert f"YTDLP_KEY_FINGERPRINT={ytdlp_key.FINGERPRINT}" in lock


# ------------------------------------------------------------------ updater
def test_parse_sums_and_versions():
    text = (FIXTURES / "SHA2-256SUMS").read_text()
    assert len(updater.parse_sums(text)) == 64
    with pytest.raises(updater.UpdateError):
        updater.parse_sums(text, "not-there")
    assert updater.version_tuple("2026.11.23") < updater.version_tuple("2026.11.23.1")
    assert updater.version_tuple("2026.12.01") > updater.version_tuple("2026.11.23")
    for bad in ["latest", "2026.1.1", "../x", ""]:
        with pytest.raises(updater.UpdateError):
            updater.version_tuple(bad)


def test_fetch_refuses_plain_http():
    with pytest.raises(updater.UpdateError, match="non-HTTPS"):
        updater.fetch("http://github.com/x")


@pytest.mark.skipif(sys.platform != "darwin", reason="needs codesign")
def test_install_keeps_previous_and_never_touches_bundle(tmp_path, monkeypatch):
    bin_dir = tmp_path / "support" / "bin"
    bundle = tmp_path / "Coda.app" / "Contents" / "Resources" / "bin"
    monkeypatch.setattr(paths, "SUPPORT_BIN", bin_dir)
    monkeypatch.setattr(paths, "BUNDLED_BIN", bundle)
    bundled = make_exe(bundle / "yt-dlp", "#!/bin/sh\necho 2026.11.23\n")
    before = bundled.read_bytes()

    old = make_exe(bin_dir / "yt-dlp", "#!/bin/sh\necho 2026.11.30\n")
    new = make_exe(bin_dir / ".yt-dlp.download", "#!/bin/sh\necho 2026.12.01\n")
    sha = updater.sha256_file(new)
    live = updater.install_verified(new, sha, "2026.12.01", bin_dir)

    assert live == bin_dir / "yt-dlp"
    assert updater.run_version(live) == "2026.12.01"
    assert (bin_dir / "yt-dlp.prev").read_text() == old.read_text() or \
        updater.run_version(bin_dir / "yt-dlp.prev") == "2026.11.30"
    assert json.loads((bin_dir / "yt-dlp.json").read_text())["signed_by"] == ytdlp_key.FINGERPRINT
    assert bundled.read_bytes() == before
    assert paths.tool("yt-dlp") == str(live)

    updater.reset()
    assert not (bin_dir / "yt-dlp").exists() and not (bin_dir / "yt-dlp.prev").exists()
    assert paths.tool("yt-dlp") == str(bundled)


def test_install_rejects_checksum_mismatch(tmp_path):
    new = make_exe(tmp_path / ".yt-dlp.download", "#!/bin/sh\necho 2026.12.01\n")
    with pytest.raises(updater.UpdateError, match="checksum"):
        updater.install_verified(new, "0" * 64, "2026.12.01", tmp_path)
    assert not new.exists() and not (tmp_path / "yt-dlp").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="needs codesign")
def test_install_rejects_wrong_version(tmp_path):
    new = make_exe(tmp_path / ".yt-dlp.download", "#!/bin/sh\necho 1999.01.01\n")
    with pytest.raises(updater.UpdateError, match="version"):
        updater.install_verified(new, updater.sha256_file(new), "2026.12.01", tmp_path)
    assert not (tmp_path / "yt-dlp").exists()


def test_update_aborts_on_bad_signature(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SUPPORT_BIN", tmp_path / "bin")
    monkeypatch.setattr(updater, "current", lambda: {"version": "2026.01.01", "source": "bundled"})
    monkeypatch.setattr(updater, "latest_tag", lambda: "2026.11.23")
    sums = (FIXTURES / "SHA2-256SUMS").read_bytes().replace(b"yt-dlp_macos", b"yt-dlp_macoz")
    files = {"SHA2-256SUMS": sums, "SHA2-256SUMS.sig": (FIXTURES / "SHA2-256SUMS.sig").read_bytes()}
    downloads = []

    def fake_fetch(url, limit=0, to=None):
        downloads.append(url)
        return files[url.rsplit("/", 1)[1]]
    monkeypatch.setattr(updater, "fetch", fake_fetch)
    with pytest.raises(updater.UpdateError, match="signature"):
        updater.update()
    assert not any(u.endswith("yt-dlp_macos") for u in downloads)   # binary never fetched
    assert not (tmp_path / "bin" / "yt-dlp").exists()


def test_update_says_current(monkeypatch):
    monkeypatch.setattr(updater, "current", lambda: {"version": "2026.11.23", "source": "bundled"})
    monkeypatch.setattr(updater, "latest_tag", lambda: "2026.11.23")
    assert updater.update()["status"] == "current"


def test_no_writes_inside_app_bundle():
    src = (ROOT / "coda" / "updater.py").read_text()
    assert "BUNDLED_BIN" not in src


# ------------------------------------------------------------------ CLI tool report
def test_check_tools_report_runs():
    r = subprocess.run([sys.executable, str(ROOT / "ringtone.py"), "--check-tools"],
                       capture_output=True, text=True, timeout=120,
                       env={**os.environ})
    data = json.loads(r.stdout)
    assert set(data["tools"]) == {"ffmpeg", "ffprobe", "yt-dlp", "deno"}
