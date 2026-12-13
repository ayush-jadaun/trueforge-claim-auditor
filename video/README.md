# BimaAudit product video

A silent, 54-second product video for the landing page, built as a deterministic HTML scene and
rendered frame by frame. No stock footage or generated imagery: every frame is HTML/CSS/SVG in the
brand palette and fonts from `docs/design/bimaaudit/` (Geist, Geist Mono, the BimaAudit lockup).

All figures come from the rules engine's output for `cases/sample-settlement-pdf` (synthetic data),
and the video carries a persistent "Sample claim · synthetic data" label.

## Files

| File | What it is |
|---|---|
| `scene.html` | The animation. `window.seek(t)` sets every element's state for time `t` (seconds). Nothing animates on its own. `?format=mobile` gives the 1080x1350 version; `?t=31` previews one moment. |
| `render.mjs` | Opens the scene in Playwright's Chromium, seeks each frame (30 fps), screenshots it to `frames/`, then encodes with ffmpeg and deletes the frames. |
| `package.json` | Dev dependencies: `playwright` (pinned to 1.63.0 so it uses the installed Chromium 1243), `@fontsource/geist-sans`, `@fontsource/geist-mono` (fonts load locally, so renders are offline and repeatable). |

## Outputs (in `web/public/media/`)

- `bimaaudit-demo.mp4`: 1920x1080, H.264, yuv420p, CRF 22, faststart, no audio
- `bimaaudit-demo.webm`: 1920x1080, VP9 (two-pass, CRF 34), no audio
- `bimaaudit-demo-poster.jpg`: the discrepancy scene at 35 s
- `bimaaudit-demo-mobile.mp4`: 1080x1350 (4:5) recomposition for phones
- `bimaaudit-demo.json`: `{duration_s, width, height, fps, has_audio, poster_t, sources, chapters:[{t, title}]}` for chapter labels

## Re-render

Needs Node 18+ and `ffmpeg` on PATH.

```bash
cd video
npm install
npx playwright install chromium      # only if Chromium 1243 isn't already in ms-playwright
node render.mjs --mobile             # 1080x1350 phone cut (run first so the json lists it)
node render.mjs                      # 1920x1080 mp4 + webm + poster + json
```

Options: `--stills 6,18.5,35` writes PNG stills to `frames/stills/` for checking without encoding;
`--keep` keeps the frames; `--fps 30`; `--out <dir>`.

## Editing

Timings live at the top of the script in `scene.html`: `CHAPTERS` (also written to the json),
`CAPS` (on-screen captions, each with in/out times) and one block per scene inside `seek()`.
Motion uses only eased tweens (cubic/quartic/quintic out and in-out), masked line reveals and
clip-path wipes: no springs, glows, blurs or gradients.
