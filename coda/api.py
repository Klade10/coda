"""The one Python object the Coda window can call (pywebview js_api).

Rules (security review, item 6):
  * Only public methods of this class are reachable from the page. Everything
    else is kept in underscore attributes, which pywebview doesn't expose.
  * The page never sends file paths. Songs are registered here (downloads,
    or files picked in the native Open dialog) and the page refers to them by id.
  * Every value from JavaScript is checked: ids, times, mode names, text length.
  * Slow work runs on background threads and reports back through Coda.event().
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from coda import core, paths, updater

MAX_TEXT = 500


class Api:
    def __init__(self, download_dir: Path, out_dir: Path) -> None:
        self._download_dir = download_dir
        self._out_dir = out_dir
        self._window: Any = None                 # set by run_app(); never exposed
        self._lock = threading.Lock()
        self._songs: dict[str, Path] = {}        # id -> path the user is allowed to use
        self._results: dict[str, core.SearchResult] = {}
        self._song_id: Optional[str] = None
        self._duration = 0.0
        self._levels: list[float] = []
        self._saved: Optional[Path] = None
        self._saved_plan: Optional[core.ClipPlan] = None
        self._player: Optional[subprocess.Popen] = None
        self._play_token = 0
        self._tmp = tempfile.TemporaryDirectory(prefix="coda-")

    # ------------------------------------------------------------------ plumbing
    def _emit(self, payload: dict) -> None:
        if self._window is not None:
            self._window.evaluate_js(f"window.Coda && Coda.event({json.dumps(payload)})")

    def _job(self, kind: str, work: Callable[[], Any]) -> str:
        job = uuid.uuid4().hex[:8]

        def run() -> None:
            try:
                data = work()
                self._emit({"type": kind, "job": job, "ok": True, "data": data})
            except core.RingtoneError as e:
                self._emit({"type": kind, "job": job, "ok": False, "error": str(e)})
            except Exception as e:  # keep the window alive, say what happened
                self._emit({"type": kind, "job": job, "ok": False,
                            "error": f"Something went wrong: {e}"})

        threading.Thread(target=run, daemon=True).start()
        return job

    def _register(self, path: Path) -> dict:
        path = core.safe_path(path)
        for sid, p in self._songs.items():
            if p == path:
                return {"id": sid, "name": path.stem}
        sid = uuid.uuid4().hex[:12]
        self._songs[sid] = path
        return {"id": sid, "name": path.stem}

    def _song(self, song_id: Any) -> Path:
        if not isinstance(song_id, str) or song_id not in self._songs:
            raise core.RingtoneError("Please choose a song first.")
        return self._songs[song_id]

    @staticmethod
    def _text(value: Any, what: str) -> str:
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            raise core.RingtoneError(f"That {what} doesn't look right.")
        return value.strip()

    @staticmethod
    def _mode(value: Any) -> core.Mode:
        if not isinstance(value, str) or value not in core.MODES:
            raise core.RingtoneError("Unknown edition.")
        return core.MODES[value]

    def _time(self, value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise core.RingtoneError("That time doesn't look right.")
        return float(value)

    def _plan(self, start: Any, mode: Any) -> core.ClipPlan:
        if self._song_id is None:
            raise core.RingtoneError("Please choose a song first.")
        return core.plan_clip(self._songs[self._song_id], self._duration,
                              self._time(start), self._mode(mode))

    # ------------------------------------------------------------------ loading
    def check_tools(self) -> dict:
        missing = core.missing_tools("ffmpeg", "ffprobe", "yt-dlp", "deno")
        return {
            "missing": [{"tool": t, "fix": core.TOOL_HINTS[t]} for t in missing],
            "blocking": any(t in ("ffmpeg", "ffprobe") for t in missing),
            "modes": [{"name": m.name, "label": m.label, "seconds": m.seconds}
                      for m in core.MODES.values()],
        }

    # ------------------------------------------------------------------ source
    def search(self, query: Any) -> str:
        query = self._text(query, "search")

        def work() -> list[dict]:
            results = core.search_youtube(query)
            with self._lock:
                self._results = {r.video_id: r for r in results}
            return [{"id": r.video_id, "title": r.title, "channel": r.channel,
                     "duration": r.duration} for r in results]
        return self._job("search", work)

    def download(self, kind: Any, value: Any, whole_playlist: Any = None) -> str:
        """kind 'result' (value = a search result id) or 'link' (value = a URL)."""
        if kind == "result":
            value = self._text(value, "choice")
            if value not in self._results:
                raise core.RingtoneError("Please search again and pick a result.")
            url, playlist = self._results[value].url, False
        elif kind == "link":
            url = self._text(value, "link")
            if not core.is_url(url):
                raise core.RingtoneError("Paste a YouTube link (youtube.com or youtu.be).")
            playlist = whole_playlist if isinstance(whole_playlist, bool) else None
        else:
            raise core.RingtoneError("Unknown source.")

        def progress(p: dict) -> None:
            self._emit({"type": "progress", **p})

        def work() -> dict:
            paths = core.download_audio(url, self._download_dir, playlist, on_progress=progress)
            with self._lock:
                songs = [self._register(p) for p in paths]
            return {"songs": songs, "folder": self._download_dir.name}
        return self._job("download", work)

    def link_has_playlist(self, url: Any) -> dict:
        url = self._text(url, "link")
        ok = core.is_url(url)
        return {"valid": ok, "playlist": ok and core.has_playlist(url),
                "playlist_only": ok and core.is_playlist_only_url(url)}

    def open_file(self) -> Optional[dict]:
        """Native Open dialog: the only way the page can reach a file on disk."""
        import webview
        exts = ";".join(f"*{e}" for e in sorted(core.AUDIO_EXTENSIONS))
        picked = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False,
            file_types=(f"Audio files ({exts})",))
        if not picked:
            return None
        path = Path(picked[0] if isinstance(picked, (list, tuple)) else picked)
        if not path.is_file():
            raise core.RingtoneError("That file couldn't be opened.")
        with self._lock:
            return self._register(path)

    # ------------------------------------------------------------------ the cut
    def load_song(self, song_id: Any, mode: Any) -> str:
        path = self._song(song_id)
        mode_ = self._mode(mode)

        def work() -> dict:
            duration = core.get_duration(path)
            levels = core.measure_loudness(path)
            start = core.find_loudest_start(levels, mode_.seconds)
            with self._lock:
                self._song_id, self._duration, self._levels = song_id, duration, levels
            plan = core.plan_clip(path, duration, start, mode_)
            return {"id": song_id, "name": path.stem, "ext": path.suffix.lstrip(".").upper(),
                    "duration": duration, "levels": levels,
                    "start": plan.start, "length": plan.length,
                    "lufs": round(core.window_loudness(levels, plan.start, plan.length), 1)}
        return self._job("song", work)

    def place(self, start: Any, mode: Any) -> dict:
        """Clamp a proposed window to the song; returns where it really is."""
        plan = self._plan(start, mode)
        return {"start": plan.start, "length": plan.length}

    def find_chorus(self, mode: Any) -> dict:
        mode_ = self._mode(mode)
        if self._song_id is None:
            raise core.RingtoneError("Please choose a song first.")
        start = core.find_loudest_start(self._levels, mode_.seconds)
        plan = self._plan(start, mode)
        return {"start": plan.start, "length": plan.length,
                "lufs": round(core.window_loudness(self._levels, plan.start, plan.length), 1)}

    def listen(self, start: Any, mode: Any) -> str:
        plan = self._plan(start, mode)
        return self._play(lambda: core.render_clip(plan, Path(self._tmp.name) / "preview.m4a"),
                          plan.start, plan.length)

    def listen_saved(self) -> str:
        if self._saved is None or self._saved_plan is None:
            raise core.RingtoneError("Nothing saved yet.")
        saved, plan = self._saved, self._saved_plan
        return self._play(lambda: saved, plan.start, plan.length)

    def _play(self, make_file: Callable[[], Path], start: float, length: float) -> str:
        self.stop()
        with self._lock:
            self._play_token += 1
            token = self._play_token

        def work() -> dict:
            clip = make_file()
            with self._lock:
                if token != self._play_token:          # stopped while rendering
                    return {"stopped": True}
                self._player = core.start_player(clip)
                player = self._player
            self._emit({"type": "play-start", "start": start, "length": length})
            player.wait()
            return {"stopped": token != self._play_token}
        return self._job("play-end", work)

    def stop(self) -> None:
        with self._lock:
            self._play_token += 1
            player, self._player = self._player, None
        if player is not None and player.poll() is None:
            player.terminate()

    def save(self, start: Any, mode: Any) -> str:
        plan = self._plan(start, mode)
        self.stop()

        def work() -> dict:
            out = core.render_clip(plan, core.output_path_for(plan.source, self._out_dir, plan.mode))
            with self._lock:
                self._saved, self._saved_plan = out, plan
            return {"file": out.name, "length": plan.length, "start": plan.start,
                    "end": plan.end, "mode": plan.mode.name, "label": plan.mode.label,
                    "in_icloud": core.is_in_icloud(out)}
        return self._job("saved", work)

    # ------------------------------------------------------------------ send
    def _saved_file(self) -> Path:
        if self._saved is None or not self._saved.exists():
            raise core.RingtoneError("Save the cut first.")
        return self._saved

    def send_icloud(self) -> dict:
        target = core.copy_to_icloud(self._saved_file())
        return {"file": target.name}

    def send_usb(self) -> dict:
        m4r = core.make_m4r(self._saved_file())
        core.reveal_in_finder(m4r)
        return {"file": m4r.name}

    def show_in_finder(self) -> dict:
        core.reveal_in_finder(self._saved_file())
        return {}

    def show_downloads(self) -> dict:
        core.open_folder(self._download_dir)
        return {}

    # ------------------------------------------------------------------ colophon
    def about(self) -> dict:
        return {"version": paths.app_version(), "frozen": paths.FROZEN}

    def credits(self) -> dict:
        """Components, versions, licences and the ffmpeg source details,
        generated at build time (build/credits/credits.json)."""
        from coda import COPYRIGHT
        f = paths.CREDITS_DIR / "credits.json"
        if not f.is_file():
            return {"version": paths.app_version(), "components": [], "built": False,
                    "copyright": COPYRIGHT}
        data = json.loads(f.read_text(encoding="utf-8"))
        data["version"] = paths.app_version()
        data["copyright"] = COPYRIGHT
        data["built"] = True
        return data

    def licence_text(self, component: Any) -> str:
        """Full licence text of one listed component (never an arbitrary file)."""
        name = self._text(component, "component")
        data = self.credits()
        for c in data.get("components", []):
            if c.get("id") == name and c.get("licence_file"):
                p = (paths.CREDITS_DIR / c["licence_file"]).resolve()
                if p.parent == paths.CREDITS_DIR.resolve() / "licences" and p.is_file():
                    return p.read_text(encoding="utf-8", errors="replace")
        raise core.RingtoneError("No licence text for that component.")

    # ------------------------------------------------------------------ YouTube support
    def youtube_support(self) -> str:
        return self._job("yt-status", updater.current)

    def update_youtube_support(self) -> str:
        def progress(msg: str) -> None:
            self._emit({"type": "yt-progress", "message": msg})

        def work() -> dict:
            try:
                return updater.update(progress)
            except updater.UpdateError as e:
                raise core.RingtoneError(str(e))
        return self._job("yt-update", work)

    def reset_youtube_support(self) -> str:
        return self._job("yt-reset", updater.reset)

    def quit(self) -> None:
        self.stop()
        if self._window is not None:
            self._window.destroy()


def run_app(download_dir: Path, out_dir: Path, debug: bool = False) -> None:
    import webview

    api = Api(download_dir, out_dir)
    index = paths.WEB_DIR / "index.html"
    window = webview.create_window(
        "Coda", url=str(index), js_api=api,
        width=1200, height=800, min_size=(1200, 800),
        background_color="#FBF8F2", text_select=False,
        on_top=True,               # bring it in front of the terminal/editor…
    )
    api._window = window
    window.events.closed += api.stop

    def settle() -> None:          # …then let it behave like a normal window
        window.on_top = False
    window.events.loaded += settle
    webview.start(debug=debug, private_mode=True)
