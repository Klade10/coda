# Coda 1.0.0

**Turn any song into an iPhone ringtone, alarm or text tone, on your Mac.**

Find a song by name on YouTube or open one from your Mac. Coda shows its loudness, picks the loudest stretch ("Find the chorus"), lets you nudge it and listen, then saves an iPhone-ready file and sends it to your phone through iCloud Drive or a USB cable. Everything it needs is inside the app, so you don't need Homebrew, Python or anything else installed.

- **Search by name, paste a YouTube link, or open a file** (MP3, M4A, WAV, FLAC, AAC, AIFF, OGG)
- **Find the chorus:** jumps to the loudest passage of the song
- **Three editions:** Ringtone (29 s), Alarm (29 s with a gentle 4 s fade-in), Text tone (5 s)
- **Send:** iCloud Drive (recommended), USB cable (`.m4r` for Finder), or Show in Finder
- **Keep YouTube working:** *Check for YouTube support update* downloads the newest yt-dlp after verifying its signature and checksum

## Requirements

- A Mac with **Apple Silicon** (M1 or later). Intel Macs aren't supported in this version.
- **macOS 14 Sonoma or later**
- To set the tone straight from the Files app: an iPhone with **iOS 26 or later**. Older iPhones can use the USB-cable method.

## Install

1. Download **`Coda-1.0.0.dmg`** from the Assets below.
2. *(Optional but recommended)* Check the download is intact. In Terminal, run:

   ```bash
   shasum -a 256 ~/Downloads/Coda-1.0.0.dmg
   ```

   This calculates the file's fingerprint. It must print exactly:

   ```
   b94f18be76730a7d02172220faa0dde962b5732b5bec2504475c267f4f585b36  Coda-1.0.0.dmg
   ```

   If it's different, don't open it; download it again.
3. Open the `.dmg` and **drag Coda onto the Applications folder**.
4. **Open Coda from Applications.** The first time, macOS stops it with *"Apple could not verify “Coda” is free of malware…"*. Click **Done**.
5. Open **System Settings › Privacy & Security**, scroll down to **Security**, and next to *"“Coda” was blocked…"* click **Open Anyway**. Enter your Mac password, then click **Open Anyway** once more.

From then on, Coda opens normally.

**Why step 5?** Coda isn't signed with a paid Apple Developer ID or notarized by Apple. macOS blocks apps it can't trace to a registered developer until you approve them once. That's what *Open Anyway* does, for Coda only. You can check that your copy is the one published here with the SHA-256 above.

## Where your files go

| What | Where |
| --- | --- |
| Downloaded songs | `~/Music/Coda/Downloads` |
| Saved tones | **iCloud Drive › Ringtones** (or `~/Music/Coda/Ringtones` if iCloud Drive is off) |
| YouTube support updates | `~/Library/Application Support/Coda/bin` |

Coda never changes your original songs and never writes inside the app itself.

## Known limits

- **Unsigned:** the one-time *Open Anyway* step above is needed. The app doesn't update itself; get new versions from this Releases page.
- **Apple Silicon and macOS 14+ only.**
- **YouTube changes often.** If downloads start failing (for example "HTTP Error 403"), use *Check for YouTube support update* on the Source screen. *Reset YouTube support to bundled version* undoes it.
- **Downloads are limited** to YouTube, to videos under 15 minutes and 50 MB, and to the first 50 songs of a playlist.
- **"Use as Ringtone" needs iOS 26 or later.** On older iOS, use the USB-cable method.
- **Apple Music downloads** (`.m4p`) are copy-protected and can't be used.
- Only download music you have the right to use.

## What's inside, and licences

| Component | Version | Licence |
| --- | --- | --- |
| FFmpeg (ffmpeg, ffprobe), static arm64 build by Martin Riedl | 9.1 | **GPL v3 or later** |
| yt-dlp | 2026.11.23 | Unlicense |
| Deno | 2.9.8 | MIT |
| Python | 3.13.17 | PSF |
| pywebview, pyobjc, bottle, proxy_tools, typing_extensions, certifi | see Colophon | BSD / MIT / PSF / MPL-2.0 |
| Fraunces and Inter fonts | | SIL Open Font License 1.1 |

The full licence texts, exact versions and source links for every component are in the app: open Coda and click **Colophon** at the bottom of the welcome page.

**FFmpeg.** Coda includes FFmpeg, which is free software licensed under the **GNU General Public License, version 3 or later** (this build is configured with `--enable-gpl --enable-version3`). Coda runs it as a separate program. The complete corresponding source for the exact binaries shipped:

- FFmpeg 9.1 source code: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz
- Build scripts used for these binaries (commit `78d7b7d9ff77fe8442c727636c0386a8a23b6adf`): https://git.martin-riedl.de/ffmpeg/build-script/src/commit/78d7b7d9ff77fe8442c727636c0386a8a23b6adf
- Library versions in this build: https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/versions.txt
- GNU GPL v3 text: https://www.gnu.org/licenses/gpl-3.0.txt

The binaries are signed by their builder (Developer ID: Martin Riedl, KU3N25YGLU) and were verified against their published SHA-256 when Coda was built.

## Checksum

```
b94f18be76730a7d02172220faa0dde962b5732b5bec2504475c267f4f585b36  Coda-1.0.0.dmg
```
