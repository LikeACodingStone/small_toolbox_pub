# RingPlayer for Android 12

RingPlayer is a native Java music player for Android 12 that sorts songs while you listen. Pick a music folder, play it, and tap a genre button to move the current song (or the singer's whole set) into a genre subfolder without interrupting playback. You can also delete to a recoverable trash, undo moves and deletions, and show synced lyrics.

Branch `Audio05_Android_Player`, split out of `Audio04_QMeiaPlayer/Android12_App`.

| | |
|---|---|
| Package | `com.qmedia.classifier` |
| Min / target SDK | 31 / 32 (Android 12, sideload build; not set up for Google Play) |
| Compile SDK | 35 |
| Build | Android Gradle Plugin 8.7.3, Gradle 8.9 (wrapper included), JDK 17 |
| Dependencies | None beyond the Android platform (no AndroidX) |

## Requirements

- **JDK 17**: set `JAVA_HOME` to it, or put its `java` on your `PATH`
- **Android SDK** with `platforms;android-35`, `build-tools;34.0.0` and `platform-tools` (for `adb`)
- The SDK location, given by `ANDROID_HOME` or by `sdk.dir=` in a `local.properties` file in this folder

### One-time setup on Linux (Ubuntu)

```bash
sudo apt install openjdk-17-jdk

# Android command-line tools: get the current "Command line tools only" link from
# https://developer.android.com/studio
mkdir -p ~/Android/Sdk/cmdline-tools && cd ~/Android/Sdk/cmdline-tools
wget https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
unzip commandlinetools-linux-*_latest.zip && mv cmdline-tools latest

# Add these three lines to ~/.bashrc
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
export ANDROID_HOME=$HOME/Android/Sdk
export PATH=$PATH:$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools

sdkmanager --licenses
sdkmanager "platforms;android-35" "build-tools;34.0.0" "platform-tools"
```

## Build with `build.sh` (from any directory)

`build.sh` changes to the project folder by itself, so you can run it from anywhere, including through a symlink on your `PATH`:

```bash
/path/to/Audio05/build.sh [command] [-o DIR]
```

| Command | Gradle task | Result |
|---|---|---|
| `debug` (default) | `assembleDebug` | `app/build/outputs/apk/debug/RingPlayer.apk` |
| `release` | `assembleRelease` | `app/build/outputs/apk/release/RingPlayer.apk` (unsigned) |
| `check` | `assembleDebug lintDebug` | Debug APK and lint report |
| `compile` | `compileDebugJavaWithJavac` | Fast compile check only |
| `lint` | `lintDebug` | `app/build/reports/lint-results-debug.html` |
| `install` | `installDebug` | Builds and installs on the connected device |
| `clean` | `clean` | Removes the build outputs |

`-o DIR` copies the finished APK into `DIR`. A relative `DIR` is taken from the folder you ran the command in.

Examples:

```bash
ln -s /path/to/Audio05/build.sh ~/.local/bin/ringplayer-build   # once

ringplayer-build                 # debug APK
ringplayer-build -o ~/apks       # debug APK, copied to ~/apks/RingPlayer.apk
ringplayer-build install         # build and install over adb
ringplayer-build --help
```

## Build with Gradle directly

Run these from this folder:

```bash
./gradlew assembleDebug          # debug APK
./gradlew assembleDebug lintDebug
./gradlew installDebug           # install on the connected device
./gradlew clean
```

On Windows, use `gradlew.bat` instead of `./gradlew`.

## Build with Android Studio

1. Open **this folder** (the one containing `settings.gradle`) in Android Studio Ladybug or newer.
2. Set the Gradle JDK to **JDK 17** (Settings → Build Tools → Gradle → Gradle JDK).
3. Let Android Studio sync and install **Android SDK Platform 35** and the build tools it asks for.
4. Choose an Android 12 (API 31 or 32) device or emulator and click Run.

## Install on a phone

1. Turn on **Developer options → USB debugging** on an Android 12 phone and connect it.
2. Check that `adb devices` lists the phone.
3. Run `build.sh install`, or install an APK you already built with `adb install -r app/build/outputs/apk/debug/RingPlayer.apk`.

## Troubleshooting

- **`SDK location not found`**: set `ANDROID_HOME`, or create `local.properties` in this folder containing `sdk.dir=/home/<you>/Android/Sdk`.
- **`Unsupported class file major version` or a JDK error**: Gradle is running on the wrong JDK. Point `JAVA_HOME` at JDK 17.
- **`./gradlew: Permission denied`**: run `chmod +x gradlew` (`build.sh` does this for you).
- **Android Studio reports `prepareKotlinBuildScriptModel` missing in `:app`**: you opened the `app` subfolder. Open the project root instead and choose **Sync Project with Gradle Files**. The app module forwards this IDE tooling task to the root task.
- **The release APK won't install**: the release build is unsigned. Install the debug APK, or sign the release with `apksigner`.

## First launch and folder access

Tap the **SOURCE FOLDER** card and pick your music folder, including any albums below it.
The music loads immediately, paused. The chevron (⌄) on the right of the card lists the five
most recently opened folders; pick one to reopen it without the system picker. Folders that
drop off the list release their storage grant. If a grant has expired, the app asks you to pick
the folder again.

Tap **CLASSIFY** (top right) once to choose the folder that receives the genre subfolders.
The path is remembered and not shown on screen (long press the button to see it); tap again
to choose a different folder. If no classify folder is set when you tap a genre, the picker
opens first and the genre is applied after you choose. The button reads **SET CLASSIFY** on an
amber background until a folder is set. The scanner excludes `classify`, `tmp_trash` and the
chosen classify folder, so moved tracks are not loaded again.

Android's system folder picker grants persistent access. Android 12 prevents
selecting certain protected folders and storage roots. Use ordinary music subfolders.

Cancellation leaves the existing library unchanged. If access is revoked, tap SOURCE FOLDER (or CLASSIFY) and choose the folder again. Prefer local device storage or an SD card: document-provider support for moving, deleting and writing varies. A provider that cannot move natively uses copy-then-delete; a failed source deletion cleans up the new copy and reports an error.

## Behavior

- Auto-scan and prepare paused after selecting a folder; remember folders, current track, mode, volume and the random queue in SQLite.
- **Classify (genre buttons):** takes the current song (and, with the singer scope, the singer's other songs) off the play list at once and moves the files in the background, so playback and every button stay responsive; the status line shows progress for multi-file batches. Taps queue up and are moved in order. Playback continues from a private disk cache to the end; a paused track stays paused. Files that fail to move return to the play list. Already-classified tracks cannot be classified or deleted again from the current session.
- **Move scope (person / people icon):** *one person* moves only the current song; *two people* (default) also moves every other unclassified track by the same singer (filename text before ` - `; names without it move alone).
- **SEQ / RANDOM (repeat / shuffle icon):** one toggle. Repeat icon = sequential; red shuffle icon = random. Random shuffles each round with no within-round repeats and avoids the same track across round boundaries when possible. Previous in random mode follows actual navigation history.
- **VOL− / VOL+:** adjust the app's volume by 10 percentage points. Android's hardware volume still controls overall media output.
- **DEL:** move current unclassified track to the source folder's `tmp_trash` without confirmation, then advance. The file name is also appended to `<classify>/cache/YYYY-MM.txt` (one file per month, created automatically; each line is `date time<TAB>file name`). Without a classify folder the deletion still happens but is not listed.
- **RESTORE MOVE:** moves the files of the most recent genre tap (one song or the whole singer's batch) back to their original folders in the background, without interrupting playback. If that tap's files are still moving, it waits for them first. Works whether the classify folder is inside or outside the music folder. Tap repeatedly to undo earlier taps; the last 20 batches per source folder survive restarts. Dimmed when there is nothing to move back.
- **RESTORE:** restore most recent deletion to its original parent folder, without interrupting playback. Up to ten records per source folder survive restarts. The oldest retained file is permanently removed before admitting an eleventh deletion. Names are numbered on collision. If an original parent folder has been deleted externally, restoration reports an error and keeps the trash record. If a retained file was already removed from `tmp_trash` outside the app, its record is dropped and deleting keeps working.
- **Genres / lyrics (eye icon):** one toggle. Open eye = genre grid shown. Crossed eye = genres hidden and the panel shows the current song's lyrics instead; the other controls shrink (one-line source folder, times beside PREV/PAUSE/NEXT, volume and toggles in one row) so the lyrics get most of the screen. Lyrics scroll with playback: timed `.lrc` lines highlight and stay centred; untimed lyrics scroll in proportion to the play position. Touching the lyrics pauses auto-scroll for a few seconds. Lyrics come from `Song.lrc` or `Song.txt` beside `Song.mp3` (UTF-8, UTF-16 or GBK), else from lyrics embedded in the file (MP3 ID3 USLT, FLAC/OGG/Opus `LYRICS`, M4A `©lyr`).
- Long press the name, folder or log to view its full text. All application messages are English; Android system dialogs follow the device language.
- Playback continues in the background with notification and lock-screen media controls; audio focus pauses or ducks playback, and headphone disconnection pauses it.

Scanning excludes hidden files, `tmp_trash` and `classify`. MP3, WAV, OGG, Opus, FLAC, AAC and M4A playback depends on Android's codecs; WMA commonly has no platform decoder and is skipped. Unplayable files are not deleted. File loading uses a single private cache file, released on track change; disk space for the current track is required. After a process crash, stale playback caches are removed on next service startup.

The track counter refers to the remaining source list. A just-classified track may display `0 / N` while it finishes playing. Scanning and file operations run off the UI thread. Large files or slow/cloud providers can take time; the app displays a loading/busy state.

## Source layout

- `MainActivity.java`: native adaptive layout, folder picker and controls.
- `PlayerService.java`: playback service, media session, history and operations.
- `Documents.java`: Android Storage Access Framework scanning and file operations.
- `Store.java`: SQLite settings, retained-deletion and undoable-move records.
- `Lyrics.java`: sidecar and embedded lyrics loading, LRC parsing.
- `Track.java`: persisted track metadata.
- `design/`: visual concepts (SVG) and their rendering scripts; `design/icons.py` also writes `res/drawable/ic_*.xml` (not needed at runtime).

## Device acceptance checks

Use a disposable music folder for initial testing:

1. Pick the music folder, confirm Opus/MP3 files appear and remain paused until PLAY is tapped.
2. Classify during playback and while paused; verify the file moves and playback position does not reset.
3. Test sequence/random, lock-screen controls, headphone unplug, background playback, and phone-call/audio-focus interruption. Confirm wired, USB, and Bluetooth headphone removal pauses playback, including during track loading. A fresh launch starts paused; returning to the app while its playback service is running preserves the current playing or paused state.
4. Delete tracks; restore; check `classify/cache/YYYY-MM.txt` lists them; test same-name collisions and the eleven-deletion boundary.
5. Classify with both move scopes, then RESTORE MOVE; confirm the files return and the current song keeps playing.
6. Hide genres and check lyrics from a `.lrc` sidecar and from an MP3/FLAC with embedded lyrics.
7. Close and reopen the app; confirm state, recent folders and retained files survive.
8. Test your SD card/document provider, permission revocation, unavailable files and low-storage behavior.

A successful build does not replace device checks for audio and document-provider behavior.
