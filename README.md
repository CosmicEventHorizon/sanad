<p align="center">
  <img src="launcher/src/main/res/drawable-nodpi/day1_mark.png" width="150" alt="Day1" />
</p>
<h1 align="center">SANAD</h1>
<p align="center">Scan and organize maternal and neonatal health records.</p>
<p align="center">
  <a href="https://github.com/CosmicEventHorizon/sanad/releases/latest">Download APK</a> ·
  <a href="docs/README.md">Documentation</a>
</p>

## Features

- Eight form types with Latin and Arabic handwriting recognition.
- Camera capture and image import.
- Patient folders, saved forms and zoomable scans.
- Offline scanning, record sync and automatic updates.

## Build

JDK 17+ · Android SDK 35

```sh
./gradlew :launcher:assembleRelease :app:assembleRelease
```

APK: `launcher/build/outputs/apk/release/launcher-release.apk`

## License

[Proprietary](LICENSE). All rights reserved.
