# Play Store assets

- `icon.svg` → `icon-512.png` (store icon, 32-bit PNG) and the launcher icon in `app/src/main/res/drawable*/ic_launcher*.xml`
- `feature-graphic.svg` → `feature-graphic-1024x500.png`
- `scores/`: public-domain Bach chorales (BWV 13.6, BWV 102.7) engraved with Verovio from the
  music21 corpus, used for screenshots. Use only these (or other public-domain music) in store images.
- `screenshots/raw/`: Pixel 3 XL captures (1440x2960, demo-mode status bar); `screenshots/1-6-*.png`: framed 1080x1920 versions for upload, made with `node screenshots/frame.js raw.png out.png "Caption" "Sub caption"` (Playwright, Inter font).
