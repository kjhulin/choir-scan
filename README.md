# Choir Scan

An Android app for choir practice. Photograph a section of sheet music (or open a PDF),
highlight a section, say how the voices sit on the staves, and the phone reads the
music into one part per voice (Soprano, Alto, Tenor, Bass...) with the lyrics attached.
The sing-along player (moving highlight, lyrics on screen, your part emphasised, tempo)
builds on this; it plays instruments only and never sings the words.

Everything runs on the phone. The only network use is a one-time download of the
music-reading models (about 175 MB) from homr's GitHub releases.

## How it works

| Step | On the phone |
|---|---|
| Capture | ML Kit document scanner (finds the page edges and flattens the photo), or a PDF page rendered with `PdfRenderer`, or an image |
| Highlight | Crop box on the page (`ui/CropScreen.kt`) |
| Layout | The user picks once how voices sit on staves, e.g. SATB on 4 staves or SA/TB on 2 (`data/Layouts.kt`) |
| Notes | [homr](https://github.com/liebharc/homr) (main, Dec 2026), its Python code run by [Chaquopy](https://chaquo.com/chaquopy/), its ONNX models by ONNX Runtime for Android (`ml/OrtBridge.kt` + `python/choirscan/ort_bridge.py`) |
| Voices | homr's staves split into one part per singer following the layout (`python/choirscan/voices.py`) |
| Lyrics | ML Kit text recognition; words matched to beats by position (`python/choirscan/lyrics.py`) |
| Output | `filesDir/sections/<id>/practice.musicxml` (chosen bars) and `full.musicxml` (all bars read) |

homr's Python code is vendored unmodified in `app/src/main/python/homr`; see
`third_party/homr/README.md`. The phone's Python is 3.10 with numpy 1.26 and OpenCV 4.5,
older than homr targets; `choirscan/compat.py` papers over the differences.

## Building

Open the folder in Android Studio, or run `./gradlew assembleDebug` (JDK 17, Android SDK 36,
and Python 3.10 on the PATH for Chaquopy). GitHub Actions builds a debug APK on every push
(Actions tab, artifact `choir-scan-debug-apk`).

## Getting builds on your phone (Firebase App Distribution)

Every push to `main` can send the APK to your phone. One-time setup:

1. In the [Firebase console](https://console.firebase.google.com/) create a project and add an
   Android app with package name `com.cryptok.choirscanner` (skip the SDK steps; the app doesn't use Firebase itself).
2. Open App Distribution, click Get started, then on the Testers & Groups tab create a group
   with the alias `me` and add your email.
3. In Google Cloud console for the same project, IAM & Admin → Service accounts: create one with
   the role "Firebase App Distribution Admin" and download a JSON key.
4. In this repo, Settings → Secrets and variables → Actions, add secrets
   `FIREBASE_APP_ID` (Project settings → Your apps → App ID, like `1:123:android:abc`) and
   `FIREBASE_SERVICE_ACCOUNT` (the whole JSON key).
5. On the phone, accept the invitation email and install Firebase App Tester; new builds then
   show up there with a notification.

Without the secrets the step is skipped and the APK is still on the Actions run page.

## Tests

`tests/run_tests.py` runs the phone's Python pipeline on public-domain Bach chorale excerpts
(clean renders and simulated phone photos, in open SATB and SA/TB layouts) against
ground-truth MusicXML, using the desktop onnxruntime behind the same bridge interface.
It runs in CI. Current results: clean scans 98–100% of notes and rhythms per voice;
simulated photos 98% for SA/TB, with occasional failures on harsh open-score photos;
lyrics about 80–90% on the chorales.

## License

This app includes homr, which is AGPL-3.0, so the app is AGPL-3.0 as well (`LICENSE`).
Anyone you give the app to must be able to get this source code. The About screen credits
homr. For what is known about the licenses of the model weights' training data, see
`third_party/homr/LICENSE_FAQ.md` (one dataset is non-commercial; worth reading before
charging for the app).
