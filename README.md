# Coda

Turn any song into an iPhone **ringtone**, **alarm** or **text tone**, on your Mac.

Find a song on YouTube or on your Mac, cut the best part, and send it to your iPhone. You don't need to install any apps on the phone.

- **Search by name.** Type the song and artist; no links needed.
- **Find the chorus.** Coda measures the song's loudness and picks the loudest stretch for you.
- **Three editions:** Ringtone (29 s), Alarm (29 s, gentle fade-in) and Text tone (5 s).

Your songs stay on your Mac, and the original files are never changed.

## Download the app

**👉 [Download Coda for Mac from Releases](https://github.com/Klade10/coda/releases/latest)**

This is the easiest way. Everything Coda needs is inside the app; you don't need Homebrew, Python or Terminal.

- **Requirements:** a Mac with Apple Silicon (M1 or later), running macOS 14 Sonoma or later.
- **Install:** open `Coda-<version>.dmg` and drag Coda to Applications.
- **First launch:** Coda isn't signed with a paid Apple Developer ID, so macOS blocks it the first time. Click **Done**, then go to **System Settings › Privacy & Security** and click **Open Anyway** next to Coda. You only do this once.

The [release notes](https://github.com/Klade10/coda/releases/latest) have the checksum for verifying your download, and the full install steps.

---

## Run from source (developers)

The rest of this page is for running Coda from its source code.

### What you need

- A **Mac** running macOS
- **Python 3.11 or newer**, with **3.13 recommended**. Check with:

  ```bash
  python3 --version
  ```

  If it prints 3.10 or lower (macOS's built-in Python is 3.9), install Python 3.13 from **[python.org](https://www.python.org/downloads/macos/)** and use `python3.13` in the setup below. Coda stops with a clear message if it's started with an older Python.
- **[Homebrew](https://brew.sh)**, to install the tools below
- An **iPhone with iOS 26 or later** for the simplest way to set the tone. Older iOS versions can use the USB-cable method.

## Install

### 1. Install the tools Coda uses

```bash
brew install ffmpeg yt-dlp deno
```

- **ffmpeg** cuts, fades and measures the audio.
- **yt-dlp** downloads audio from YouTube.
- **deno** is a helper that yt-dlp needs for YouTube.

### 2. Get the code

```bash
git clone https://github.com/Klade10/coda.git
cd coda
```

This downloads the project into a folder called `coda` and moves into it.

### 3. Set up Python (once)

```bash
python3.13 -m venv .venv
.venv/bin/pip install --only-binary=:all: --no-binary=proxy-tools -r requirements.txt
```

The first line creates a private Python environment in a folder called `.venv`, so nothing is installed system-wide. (Any `python3` that's version 3.11 or newer works in place of `python3.13`.)

The second line installs **pywebview**, which draws the Coda window. The `--only-binary` part installs only ready-made packages and never compiles anything, which avoids build errors on new Xcode versions. The one exception, `proxy-tools`, is a tiny pure-Python package with nothing to compile.

> **If the folder is on an iCloud-synced Desktop or Documents folder,** use these two lines instead:
>
> ```bash
> python3.13 -m venv .venv.nosync && ln -s .venv.nosync .venv
> .venv/bin/pip install --only-binary=:all: --no-binary=proxy-tools -r requirements.txt
> ```
>
> iCloud never syncs folders whose names end in `.nosync`. Without this, iCloud can move the environment's files to the cloud, and the app hangs at start.

## Open Coda

From the project folder:

```bash
.venv/bin/python ringtone.py
```

The Coda window opens. Run the same command whenever you want to use it.

---

## Using Coda

### Loading

Coda checks that ffmpeg, yt-dlp and deno are installed. If one is missing, it tells you the exact `brew install …` command to run. You can still use songs already on your Mac without yt-dlp and deno.

### I. Source: choose a song

Pick one of the three tabs. Press **Tab** to switch between them.

- **Search by name.** Type the song and artist, then press **Enter** or click **Search**. Choose one of the top 5 results with the mouse or the **↑ ↓** keys.
- **Paste a YouTube link.** Paste a youtube.com or youtu.be link. If the video is part of a playlist, choose whether to download just that video or the whole playlist (up to 50 songs).
- **Open a file.** Choose an MP3, M4A, WAV, FLAC, AAC, AIFF or OGG file from your Mac.

Then:

- **Download and trim** (**Enter**) downloads the song and opens it on The cut.
- **Download only** (**D**) just saves the MP3 to the `mp3_downloads` folder.

Downloads are limited to videos under 15 minutes and 50 MB.

### II. The cut: pick the part you want

The chart shows how loud the song is from start to finish. **The part in plum becomes your tone.** When a song opens, Coda has already placed the plum section on the loudest part.

| To | Do this |
| --- | --- |
| Move the clip | Click or drag on the chart |
| Nudge it | **← 1 s / 1 s →** and **← 5 s / 5 s →**, or the **← →** keys (hold **⇧** for 5 s) |
| Jump to the loudest part | **✦ Find the chorus** (**A**). It moves there and plays it. |
| Choose the edition | **Ringtone**, **Alarm** or **Text tone** (**M** cycles through them) |
| Hear it | **▶ Listen** (**P**). It plays exactly what will be saved, fades included. Press again to stop. |
| Save it | **Save the cut** (**S**) |

### III. Send: get it onto your iPhone

The tone is saved as `<song name> (ringtone).m4a`, `(alarm).m4a` or `(text tone).m4a`. On a Mac with iCloud Drive, it goes to **iCloud Drive › Ringtones**; otherwise it goes to a `Ringtones` folder inside the project. Existing files are never overwritten.

Choose how to get it onto your phone:

**1. By iCloud Drive (recommended, iOS 26 or later)**

1. Click **Send to iCloud** (**1**).
2. On the iPhone, open **Files › iCloud Drive › Ringtones**. Give iCloud a moment to sync.
3. Press and hold the file, then tap **Share › Use as Ringtone**.
4. For an **alarm**, open **Clock**, edit an alarm, tap **Sound** and choose the tone. For a **text tone**, go to **Settings › Sounds & Haptics › Text Tone** and choose it.

**2. By USB cable (works without internet)**

1. Click **Prepare for Finder** (**2**). Coda makes an `.m4r` copy and shows it in Finder.
2. Plug in your iPhone, unlock it, and click it in Finder's sidebar.
3. Drag the `.m4r` file onto the iPhone window.
4. On the iPhone, choose it in **Settings › Sounds & Haptics**.

**3. Show the file (3)** opens the folder in Finder, so you can AirDrop the file or keep it.

Click **← Make another** (**N**) to start again, or press **Q** to quit.

---

## Using the terminal instead (optional)

Add arguments to the same command to work without the window:

```bash
.venv/bin/python ringtone.py --search "daft punk technologic"   # search YouTube, choose, trim
.venv/bin/python ringtone.py "https://youtu.be/VIDEO_ID"        # download a video, then trim
.venv/bin/python ringtone.py "Song.mp3"                         # trim a song you already have
.venv/bin/python ringtone.py "Song.mp3" --auto --yes            # loudest 29 s, no questions
.venv/bin/python ringtone.py "Song.mp3" --mode text --start 1:15
.venv/bin/python ringtone.py --menu                             # step-by-step questions
```

| Option | What it does |
| --- | --- |
| `source` | A YouTube link, a song file, or a folder of songs |
| `--search "…"` | Search YouTube by name. With `--yes`, it uses the first result. |
| `--mode` | `ringtone`, `alarm` or `text` |
| `--start` | Start time, such as `75` or `1:15` |
| `--auto` | Start at the loudest part |
| `--yes`, `-y` | Don't ask anything; save straight away |
| `--out-dir` | Where to save the tone |
| `--download-dir` | Where downloaded MP3s go (default: `mp3_downloads`) |
| `--playlist` / `--no-playlist` | For a video in a playlist: download all of it, or just that video |
| `--download-only` | Download the MP3s and stop |
| `--menu` | Step-by-step questions in the terminal |

While trimming in the terminal, type a time (`1:15`), `+5` or `-2` to nudge, `a` for the loudest part, `p` to listen, `s` to save, or `q` to quit.

Run `.venv/bin/python ringtone.py --help` to see every option.

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| *"Apple could not verify “Coda”…"* (downloaded app) | Expected for the unsigned app. Go to **System Settings › Privacy & Security** and click **Open Anyway** (once). |
| *"Coda needs Python 3.11 or newer"* | Install Python 3.13 from [python.org](https://www.python.org/downloads/macos/), then redo [step 3](#3-set-up-python-once) with `python3.13`. Or [download the app](#download-the-app) instead. |
| `no such file or directory: .venv/bin/python` | You're not in the project folder, so `cd` into it first. Or you haven't done [step 3](#3-set-up-python-once) yet. |
| "The Coda window needs pywebview" | You ran `python3 ringtone.py`. Use `.venv/bin/python ringtone.py` instead. |
| Nothing seems to happen | The window may have opened behind other windows. Check the Dock or use ⌘-Tab. |
| Stuck on the loading screen, or a "timed out" error | The project is in an iCloud-synced folder, and its files have been moved to the cloud. Rebuild the environment with the `.nosync` lines in [step 3](#3-set-up-python-once), or move the project to a folder that isn't synced. |
| "HTTP Error 403" or downloads stop working | YouTube changed something. Run `brew upgrade yt-dlp`. |
| "Missing: deno" or "Missing: yt-dlp" | Run `brew install deno yt-dlp`. |
| "That video is too long or too big" | Coda only downloads videos under 15 minutes and 50 MB. |
| No "Use as Ringtone" option on the iPhone | It needs iOS 26 or later. Use the USB cable method instead. |
| Apple Music songs won't open | Downloads from Apple Music (`.m4p`) are copy-protected and can't be used. |

## Good to know

- iOS rejects tones of 30 seconds or longer, so ringtones and alarms are 29 seconds.
- Coda only downloads from YouTube. It ignores yt-dlp config files, never runs commands through a shell, and only opens files you choose or that it downloaded itself.
- Only download music you have the right to use.

---

## For developers

```
ringtone.py          entry point: opens the window, or runs the terminal version
coda/core.py         all the work: search, download, loudness, cut, send (no UI)
coda/paths.py        where tools and user files live (app bundle vs source)
coda/updater.py      signature-checked yt-dlp updates (coda/pgp.py, coda/ytdlp_key.py)
coda/api.py          the Python object the window talks to (checks every input)
scripts/, packaging/ building the .dmg (see below)
coda/web/            the window: index.html, styles.css, app.js, fonts
docs/design/         approved design: screens/ open in any browser, plus the build brief
tests/               pytest suite: synthetic audio, no network
```

To run the tests:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The first line installs pytest. The second runs the tests, which make their own test audio with ffmpeg and never use the network.

### Building the Mac app

```bash
scripts/build_dmg.sh                 # builds build/pyi-dist/Coda.app and dist/Coda-<version>.dmg
scripts/test_app_no_homebrew.sh      # checks the built app works with no Homebrew on PATH
```

The build needs:
- **Python 3.13 from python.org** (not Homebrew's), so the app runs on macOS 14
- **`create-dmg`** (`brew install create-dmg`)

What the build does:
- **Packages:** installs exact, hash-pinned packages from `requirements-build*.txt` (wheels only).
- **Tools:** downloads ffmpeg, ffprobe, deno and yt-dlp, and checks each against the SHA-256 pinned in `scripts/tools.lock`. Any mismatch stops the build.
- **Signing:** signs the app ad-hoc.
- **macOS version:** checks that every binary runs on macOS 14.

The version lives in the `VERSION` file. The `.dmg` and the `build/` and `dist/` folders are never committed.

## Credits

© 2026 Prithvi Kunder. All rights reserved.

The fonts are [Fraunces](https://github.com/undercasetype/Fraunces) and [Inter](https://github.com/rsms/inter), both under the SIL Open Font License; the licence files are in `coda/web/fonts/`. Coda is built with [pywebview](https://pywebview.flowrl.com), [ffmpeg](https://ffmpeg.org) and [yt-dlp](https://github.com/yt-dlp/yt-dlp).
