"""The Python side of the Coda window: checks on values coming from the page,
and the Source → Cut → Send flow without opening a window."""

from __future__ import annotations

import math
import threading

import pytest

from coda import core
from coda.api import Api
from conftest import needs_ffmpeg


class Recorder:
    def __init__(self):
        self.events = []
        self.got = threading.Event()

    def __call__(self, payload):
        self.events.append(payload)
        if payload["type"] not in ("progress", "play-start"):
            self.got.set()

    def wait(self):
        assert self.got.wait(30), "no result from background job"
        self.got.clear()
        return self.events[-1]


@pytest.fixture
def api(tmp_path):
    a = Api(tmp_path / "dl", tmp_path / "out")
    a._emit = Recorder()
    return a


def test_only_safe_methods_are_public(api):
    public = {n for n in dir(api) if not n.startswith("_")}
    assert public == {
        "check_tools", "search", "download", "link_has_playlist", "open_file", "load_song",
        "place", "find_chorus", "listen", "listen_saved", "stop", "save", "send_icloud",
        "send_usb", "show_in_finder", "show_downloads", "quit",
        "about", "credits", "licence_text",
        "youtube_support", "update_youtube_support", "reset_youtube_support",
    }


def test_page_cannot_name_a_file(api):
    with pytest.raises(core.RingtoneError):
        api.load_song("/etc/passwd", "ringtone")
    with pytest.raises(core.RingtoneError):
        api.load_song({"path": "/etc/passwd"}, "ringtone")


def test_bad_values_from_the_page_are_refused(api):
    for bad_mode in ["doorbell", None, 3, ["ringtone"]]:
        with pytest.raises(core.RingtoneError):
            api.find_chorus(bad_mode)
    with pytest.raises(core.RingtoneError):
        api.download("link", "https://evil.com/x")
    with pytest.raises(core.RingtoneError):
        api.download("result", "dQw4w9WgXcQ")          # not from a search we ran
    with pytest.raises(core.RingtoneError):
        api.download("shell", "ls")
    with pytest.raises(core.RingtoneError):
        api.search("x" * 1000)
    with pytest.raises(core.RingtoneError):
        api.send_icloud()                                # nothing saved yet


@needs_ffmpeg
def test_flow_load_place_save(api, quiet_loud_quiet):
    sid = api._register(quiet_loud_quiet)["id"]
    api.load_song(sid, "ringtone")
    p = api._emit.wait()
    assert p["ok"], p
    assert abs(p["data"]["start"] - 60) <= 1
    assert 149 <= len(p["data"]["levels"]) <= 151

    for bad in ["10", None, math.nan, math.inf, True]:
        with pytest.raises(core.RingtoneError):
            api.place(bad, "ringtone")
    assert api.place(1000, "text") == {"start": 145.0, "length": 5.0}
    assert api.place(-5, "alarm")["start"] == 0

    api.save(30, "alarm")
    p = api._emit.wait()
    assert p["ok"], p
    assert p["data"]["file"] == "quiet-loud-quiet (alarm).m4a"
    assert (p["data"]["start"], p["data"]["end"]) == (30, 59)


def test_check_tools_reports_modes(api):
    r = api.check_tools()
    assert [m["name"] for m in r["modes"]] == ["ringtone", "alarm", "text"]
    assert isinstance(r["missing"], list)
