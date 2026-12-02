# Coda — UI design handoff

Approved design for **Coda**, the desktop UI for `ringtone.py`. Editorial-serif style: ivory paper, ink text, one plum accent.

## What's in here

| Folder | What it is |
|---|---|
| `screens/` | **Use these as the reference.** Plain HTML/CSS pages, one per screen. Open `00-landing.html` in a browser and click through: Landing → Source → Trim → Send. |
| `claude-design-source/` | The original Claude Design canvas files (`.dc.html` + `canvas.json`). They need the Claude Design runtime to render, so use them only as a markup reference. |
| `CLAUDE_CODE_PROMPT.md` | The build prompt for Claude Code. |

## Screen flow

0. **Loading → Landing** (`00-landing.html`): about 3 s loading screen (the real app checks for ffmpeg, yt-dlp and deno here), then a magazine-cover landing page. "Begin" goes to Source.
1. **Source** (`01-source.html`): tabs for YouTube link / Search by name / Open a file, a search box, a top-5 results list, then Download and trim / Download only.
2. **The cut** (`02-trim.html`): loudness map with the selected window in plum, start → end time, nudge ±1 s / ±5 s, Find the chorus, Edition (Ringtone / Alarm / Text tone), Listen, Save the cut.
3. **Send** (`03-send.html`): iCloud Drive (recommended) / USB cable (.m4r) / Show in Finder, then the two iPhone steps.

## Design tokens

```css
:root {
  --paper:   #FBF8F2;  /* background */
  --ink:     #2B2330;  /* main text, primary buttons */
  --muted:   #6E6470;  /* secondary text (passes 4.5:1 on paper) */
  --body:    #4E4552;  /* longer body copy */
  --rule:    #E4DCCF;  /* hairlines */
  --tint:    #F2EBE0;  /* selected row */
  --bar:     #D9CFC0;  /* unselected loudness bars */
  --plum:    #7B3F61;  /* the one accent: selection, links, italics */
  --plum-hover: #5A2C47;
}
```

- **Type:** Fraunces (serif, used for the masthead, headlines, song titles and italics) and Inter (sans, used for labels, buttons and small caps). Both are free under the SIL Open Font License. Bundle them locally so the app works offline.
- **Labels:** 11–12 px Inter, uppercase, letter-spacing 1.5–2.5 px.
- **Buttons:** primary = filled ink and turns plum on hover; secondary = 1 px ink outline; tertiary = text with an underline rule. Square corners, at least 44 px tall.
- **No** shadows, gradients, rounded cards or emoji.

## Keyboard shortcuts

- **Source:** Tab switch source · ↑↓ choose · Enter download and trim · D download only · Q quit
- **The cut:** P listen · S save · A find the chorus · ←/→ nudge 1 s · ⇧←/→ nudge 5 s · M edition · Q quit
- **Send:** 1 iCloud · 2 USB · 3 Finder · N make another · Q quit
