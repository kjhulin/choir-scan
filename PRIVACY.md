# Choir Scan privacy policy

_Last updated: [DATE OF FIRST RELEASE]_

Choir Scan is an Android app that reads a photo or PDF of sheet music and plays it back so you
can practice your part. It is made by Kevin Hulin ("I"). This policy explains what happens to
your information when you use it.

## The short version

- Your photos, PDFs and the music read from them **stay on your phone**. I never upload them.
- There are **no accounts, no ads and no analytics** in Choir Scan.
- The app connects to the internet for one thing of its own: a one-time download of the
  music-reading models from GitHub.
- Google's ML Kit, which the app uses for the camera scanner and for reading lyrics, sends
  Google some anonymous technical diagnostics, described below.

## What the app handles, and where it goes

| What | Where it is processed | Where it is stored | Shared with anyone? |
|---|---|---|---|
| Photos you take with the in-app scanner | On your phone, by the Google Play services document scanner | In the app's private storage on your phone | No |
| PDFs and images you open or share into the app | On your phone | In the app's private storage on your phone | No |
| Notes, rhythms and lyrics read from the music, and your practice settings | On your phone | In the app's private storage on your phone | No |
| MusicXML files you choose to share | On your phone | Wherever you send them | Only with the app or person you pick in Android's share sheet |

The app's private storage can't be read by other apps, and it is not included in Android
cloud backups. Deleting a section in the app deletes its files. Uninstalling the app deletes
everything it stored.

## Network connections

**Model download.** The first time you read music, the app downloads its recognition models
(about 175 MB) from GitHub (github.com): a copy kept in Choir Scan's own repository, or the homr
project's releases if that copy can't be reached. On mobile data the app asks first. Like any web download,
GitHub receives your device's IP address and standard request information. No information
about you or your music is sent. GitHub's handling of that information is covered by the
[GitHub Privacy Statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement).

**Google ML Kit.** The document scanner (part of Google Play services) and the on-device text
recognition used for lyrics are Google ML Kit features. The image analysis itself happens on
your phone, and your images are not sent to Google. ML Kit does send Google technical
diagnostics and usage metrics, such as device model, Android version, app package name and
version, performance figures, error codes and a per-installation identifier that is not
meant to identify you. Google encrypts this data in transit and uses it to maintain and
improve ML Kit. See [ML Kit's data disclosure](https://developers.google.com/ml-kit/android-data-disclosure)
and the [Google Privacy Policy](https://policies.google.com/privacy).

## Permissions

- **Internet**: only for the model download above (and ML Kit's diagnostics).
- **Camera**: the scanner is provided by Google Play services, which asks for camera access
  itself. Choir Scan does not hold the camera permission.
- **Files**: the app only sees the PDFs and images you pick or share to it.

## Children

Choir Scan is not directed at children under 13 and does not knowingly collect personal
information from anyone, including children.

## Changes

If this policy changes, I will update this page and the date at the top. Material changes
will also be noted in the app's release notes.

## Contact

Questions about this policy: bouncebamboom@gmail.com
