# Weblink (Weblink_Android)

An Android app that keeps your web links one tap away, in the app and in a home screen widget.

| | |
|---|---|
| **Home** | Every link is a tile. One tap opens it in the browser, or in the app that handles that site. |
| **Config** | The button at the top right adds, changes, reorders and deletes links. A deleted link can be brought back with **Undo**. |
| **Icons** | 100 built-in icons with search, or the first letter of the name, in six colours. |
| **Widget** | Touch and hold the home screen, choose **Widgets**, then **Weblink**. It scrolls and can be resized. |

Only `http` and `https` addresses are accepted; `https://` is added when missing.

The links are stored only on the phone. The app has no internet permission and is left out of Android backups, so uninstalling it deletes the links.

Package `com.qmedia.weblink`, Android 8.0 or newer (minSdk 26, targetSdk 34). Native Java, no libraries beyond the Android platform.

## Install

Download [`Weblink.apk`](https://github.com/LikeACodingStone/small_toolbox_pub/raw/Weblink_Android/Weblink.apk) (version 1.0), open it on the phone and allow installing unknown apps. It is a debug-signed build.

## Build

```bash
./build.sh            # app/build/outputs/apk/debug/Weblink.apk
./build.sh install    # build and install on the connected phone (adb)
./build.sh test       # unit tests
./build.sh --help
```

Needs JDK 17 and the Android SDK (platform 35, build-tools 34). Set `JAVA_HOME` and `ANDROID_HOME`, or `sdk.dir` in `local.properties`.
The debug APK can be installed directly. The release APK is unsigned and must be signed first.

## Icons

The link icons and the launcher icon shape are from [Material Icons](https://github.com/google/material-design-icons) by Google, Apache License 2.0.
The design is in `design/`; `design/preview.png` shows the screens.
