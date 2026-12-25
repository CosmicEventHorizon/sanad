# SANAD

Android app for digitizing maternal and neonatal health forms. Capture a photo
or import an image, extract handwriting and checkboxes on device, review the
results, and save patient records with their original scans.

[Download APK](https://github.com/CosmicEventHorizon/sanad/releases/latest)

## Features

- Eight form types with Latin and Arabic handwriting recognition.
- Patient records stored locally in Room, with Supabase synchronization.
- Original scan viewer with pinch zoom.
- Original recognition JSON saved in Room and synced for training.
- Background OTA downloads for models, configuration and app features.

## Build

Use JDK 17 or newer (tested with JDK 21), Android SDK 35 and an internet
connection for dependencies. Set `ANDROID_HOME` or `sdk.dir` in your local
`local.properties`, then run:

```sh
./gradlew :launcher:assembleRelease :app:assembleRelease
```

Install `launcher/build/outputs/apk/release/launcher-release.apk`.
The `app` APK is the downloadable feature, not the installation APK.
Android 8.0+ and ARM64 are required for the release installer.

Models and the active feature download from the configured Google Drive OTA
channel on first launch. A fresh build uses that channel's published feature;
building a modified feature does not publish it. Cloud synchronization uses
the configured Supabase project.

## Structure

| Module | Purpose |
| --- | --- |
| `app` | Compose UI, application/domain layers, Room, OCR and cloud sync. |
| `launcher` | Installed host, OTA setup and background download notifications. |
| `runtime` | Shared host/feature interface, OTA transport and asset storage. |

## Documentation

[Database schema and architecture](docs/README.md)

## License

**Proprietary. All rights reserved.** Prior written permission is required to
use, modify or distribute the original code. See [LICENSE](LICENSE).
