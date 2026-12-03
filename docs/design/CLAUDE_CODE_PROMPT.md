# Task: Build "Coda", a desktop UI for ringtone.py, and add 3 features

## Context
- `ringtone.py` (in this repo) is a working Python 3.9+ CLI for macOS. It (1) downloads audio from YouTube with yt-dlp or uses a local song, (2) lets you pick 29 s, preview with afplay/ffplay and save an iPhone-ready .m4a with fades (ffmpeg), and (3) helps send it to the iPhone through iCloud Drive or USB/Finder (.m4r). Its core functions (`get_duration`, `parse_time`, `plan_clip`, `render_clip`, `download_audio`, …) do no printing or input. Keep it that way.
- `docs/design/` holds the **approved design**. Read `docs/design/README.md` first, then open `docs/design/screens/00-landing.html` in a browser and click through all 4 screens. **Match these screens closely**: layout, type, colors, spacing and wording. The design is already approved, so don't redesign it.

## Ground rules
- Before you write code, give me a short plan: file layout, dependencies, how the UI talks to Python, and how each feature works. Wait for my OK.
- Every time you give me a terminal command, explain in plain words what it does.
- Never use `shell=True`. Always pass commands as argument lists.
- Ask before adding any dependency beyond `pywebview` and `pytest`.
- Every existing command-line flag must keep working without the UI: `--start`, `--yes`, `--out-dir`, `--download-dir`, `--playlist/--no-playlist`, `--download-only`.

## Part A: Desktop UI
- **Approach:** use **pywebview**. It opens a native macOS window that shows HTML/CSS, and the Python side does the work. Terminal UIs can't show this serif design, so don't use Textual or curses.
- **Structure:**
  - `coda/core.py`: all the logic, moved from `ringtone.py`, no UI.
  - `coda/api.py`: the Python class exposed to the page through `js_api`.
  - `coda/web/`: `index.html`, `styles.css`, `app.js`, plus fonts.
  - `ringtone.py`: stays as the entry point. With no arguments, or with `--ui`, it opens the window; with arguments, it runs the CLI.
- **Fonts:** bundle Fraunces and Inter locally (both are SIL OFL, so include their licence files). No network calls just to load fonts.
- **Screens:** build them from `docs/design/screens/`. Turn them into one single-page app with 4 views and keep the exact look. Swap the placeholder data for real data:
  - **Loading:** really check for ffmpeg, ffprobe, yt-dlp and deno while the bar fills. If one is missing, show a calm error in the same style with the `brew install …` fix.
  - **Trim:** draw the loudness map from real per-second loudness data (see B3). Clicking or dragging on the map moves the 29-second window.
  - **Listen:** plays the exact clip. While it plays, the button shows "■ Stop" and a playhead moves across the plum window.
- **Long tasks:** downloads, scanning and rendering run in background threads and report progress to the page. The window must never freeze.
- **Keyboard shortcuts:** add every shortcut listed in the README.
- **Errors:** show them inline in the same editorial style, using plain words.

## Part B: Three new features (put the logic in `coda/core.py`, then connect it to the UI and the CLI)

### B1. Search YouTube by song name
- Run `yt-dlp --ignore-config --flat-playlist --print "%(id)s\t%(title)s\t%(channel)s\t%(duration_string)s" -- "ytsearch5:<query>"`. Show the top 5 in the Source list, then download the chosen one through `download_audio()` using its watch URL.
- The query is passed as one argument after `--`. Never run it through a shell.
- CLI: `--search "artist song"`. With `--yes`, it uses the first result without asking.

### B2. Alarm and text-tone modes ("Edition" in the UI)
- Add a `Mode` dataclass holding clip length, fade-in, fade-out and the file name suffix. Starting values:
  - Ringtone: 29 s, 1 s fade in, 2 s fade out
  - Alarm: 29 s, gentle 4 s fade in, 2 s fade out
  - Text tone: 5 s, 0.1 s fade in, 0.5 s fade out
- Look up current iOS limits for custom text tones and alarm sounds, adjust the values if needed, and tell me your source.
- `plan_clip()` and `render_clip()` take their length and fades from the mode. Output files are named `<song> (ringtone|alarm|text tone).m4a`.
- CLI: `--mode ringtone|alarm|text`.

### B3. Auto-select the loudest stretch ("Find the chorus")
- Measure loudness with ffmpeg, using either `ebur128` short-term loudness or `astats` RMS readings, one per second (`ametadata=print:file=-`). Pick whichever is more robust and explain why.
- Turn the dB values into energy (`10**(dB/10)`), slide a window the length of the mode's clip across the song, and pick the start with the highest average energy. Skip silence at the very start and end.
- Write it as pure functions:
  - `measure_loudness(song) -> list[float]`, which returns per-second dB and also feeds the loudness map
  - `find_loudest_start(levels, clip_seconds) -> float`
- In the UI, "✦ Find the chorus" moves the window there, previews it, and fills in the footnote "† Loudest passage found at m:ss, −x LUFS."
- CLI: `--auto`, which can be combined with `--yes`.

## Part C: Security fixes from my review (apply all of these)
1. Add `--ignore-config` to every yt-dlp call, and put `--` before the URL or search term. Reason: yt-dlp loads `yt-dlp.conf` from the `--paths` folder, and that file can contain `--exec`. I confirmed this in testing.
2. `is_url()` accepts only YouTube hosts (youtube.com, www., m., music.youtube.com, youtu.be). Check this with `urllib.parse`.
3. Before handing any path to ffmpeg or ffprobe, make it absolute with `Path.resolve()`, and add `-protocol_whitelist file` to every ffmpeg and ffprobe call. Reason: a relative file name like `data:x.mp3` gets read as a protocol.
4. Download limits: `--max-filesize 50M`, `--match-filters "duration < 900"`, `--playlist-items 1:50`. With `--yes`, download only the first item.
5. Require `deno` before any YouTube download (yt-dlp needs it since 2025.11), with the hint `brew install deno`.
6. pywebview: expose only the `api.py` class, check every value that comes in from JavaScript (paths, times, mode names), and never let the page pick arbitrary file paths except through a native file-open dialog.

## Testing (required before you tell me it's done)
- Use pytest. Make test audio with ffmpeg lavfi (no real songs and no network in tests).
  - 60 s quiet → 30 s loud → 60 s quiet: `find_loudest_start` lands within ±1 s of 60.
  - Each mode's output duration and fades, checked with ffprobe.
  - `parse_time`, `plan_clip` keeping the clip inside the song, and `is_url` accepting and rejecting the right links.
  - Search-output parsing, using a saved sample of yt-dlp's output.
- Run the CLI from start to finish on a test file in all 3 modes, with and without `--auto`.
- Use pywebview's test approach, or Playwright against `coda/web/index.html` with a mocked API, to click through Landing → Source → Trim → Send.
- Lint: run `ruff` (or `pyflakes`) and make sure it comes back clean.
- Finish with a short summary: what changed, how to run it (with each command explained), and anything you couldn't test, such as a real YouTube download, iCloud sync, or afplay.
