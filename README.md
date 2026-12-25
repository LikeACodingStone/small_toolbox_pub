# Manhole Card Alert

Android app that notifies you when you are near a manhole card pickup spot. The distance (300 m to 2 km, default 500 m) is set
separately for exact and approximate locations.

## Install

Download `manhole-card-alert.apk` from this branch, open it on an Android 8+ phone and allow
installing unknown apps. It is a debug-signed build with the spot data as of December 2026.

## Get the spot data (required before the first build)

The data files are not in this repository (the APK above already includes them). Generate it, and repeat when new series come out.
The address lookups take about 30 minutes the first time.

    mkdir -p data app/src/main/assets
    curl -sSfL 'https://www.gk-p.jp/mhcard/?pref=zenkoku' -o /some/empty/dir/page.html
    python3 -I tools/parse_gkp.py /some/empty/dir/page.html data/spots_raw.json
    python3 -I tools/geocode.py data/spots_raw.json app/src/main/assets/spots.json data/geocache.json
    python3 -I tools/refine.py app/src/main/assets/spots.json data/osmcache.json

## Build (needs JDK 17, Android SDK 35, Gradle 8.9 or newer)

    gradle test assembleDebug

The APK is written to app/build/outputs/apk/debug/.

## Notes

- Data is from GKP's public manhole card search; coordinates are from the GSI address search,
  with some improved by facility name from OpenStreetMap (© OpenStreetMap contributors, ODbL).
  Intended for personal use: ask GKP before distributing the app with this data.
- Some coordinates are only neighbourhood level and are labelled "approximate".
- Some phones stop background apps aggressively; set this app's battery use to unrestricted.
