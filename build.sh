#!/usr/bin/env bash
# Build SpeedPlayer from any directory (also works through a symlink on PATH).
#
# Usage: build.sh [command] [-n NAME] [-i ICON] [--id SUFFIX] [-o DIR]
#   debug    (default) assembleDebug        -> app/build/outputs/apk/debug/NAME.apk
#   release  assembleRelease (unsigned)     -> app/build/outputs/apk/release/NAME.apk
#   install  build debug and install it on the connected phone (adb)
#   compile  Java compile check only (fast)
#   lint     lintDebug
#   icons    regenerate the 10 icons from design/make_icons.py
#   clean    remove build outputs
#
#   -n NAME     APK file name and the name under the launcher icon (default SpeedPlayer).
#               Each NAME is its own app: it installs next to the others, and building
#               the same NAME again updates that copy (app id com.qmedia.speedplayer.NAME)
#   -i ICON     launcher icon 1..10, or random (default random); see design/icons_preview.svg
#   --id SUFFIX use this app id suffix instead of the one made from NAME (a-z, 0-9, _)
#   -o DIR      copy the built APK into DIR (relative to where you ran the script)
#
# Examples:
#   build.sh                               SpeedPlayer.apk, random icon
#   build.sh -n Hobbit -i 9                Hobbit.apk, round door icon, its own app
#   build.sh -n Lectures                   Lectures.apk, installs next to Hobbit
#   build.sh release -n Lectures -o ~/apk
#
# Assumes JDK 17 and the Android SDK are set up (JAVA_HOME or java on PATH;
# ANDROID_HOME or sdk.dir in local.properties).
set -euo pipefail

SCRIPT="$(readlink -f "${BASH_SOURCE[0]}")"
PROJECT_DIR="$(dirname "$SCRIPT")"
CALLER_DIR="$(pwd)"
usage() { sed -n '2,27p' "$SCRIPT" | sed 's/^# \{0,1\}//'; }

ICON_NAMES=("" "The One Ring" "The Eye" "Mountain of Fire" "The White Tree" "The Reforged Sword"
            "The Elven Leaf" "The Wizard's Staff" "The Dark Tower" "The Round Door" "The Star-Glass")

need_value() { [ $# -ge 2 ] && [ -n "$2" ] || { echo "Missing value after $1" >&2; exit 2; }; }

cmd="debug"
name="SpeedPlayer"
icon="random"
id_suffix=""
out_dir=""
while [ $# -gt 0 ]; do
  case "$1" in
    -n|--name) need_value "$@"; name="$2"; shift 2 ;;
    -i|--icon) need_value "$@"; icon="$2"; shift 2 ;;
    --id)      need_value "$@"; id_suffix="$2"; shift 2 ;;
    -o|--out)  need_value "$@"; out_dir="$2"; shift 2 ;;
    -h|--help|help) usage; exit 0 ;;
    -*) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    *)  cmd="$1"; shift ;;
  esac
done

name="${name%.apk}"
if ! [[ $name =~ ^[A-Za-z0-9._\ -]+$ ]]; then
  echo "NAME may only use letters, digits, space, dot, dash and underscore: '$name'" >&2; exit 2
fi
if [ "$icon" = "random" ]; then
  icon=$(( RANDOM % 10 + 1 ))
elif ! [[ $icon =~ ^([1-9]|10)$ ]]; then
  echo "ICON must be 1..10 or random: '$icon'" >&2; exit 2
fi
# Every NAME is a separate app: derive the app id suffix from it ("My Book 2" -> my_book_2).
# The default name keeps the plain id com.qmedia.speedplayer.
if [ -z "$id_suffix" ] && [ "$name" != "SpeedPlayer" ]; then
  id_suffix=$(printf '%s' "$name" | tr 'A-Z' 'a-z' | sed -e 's/[^a-z0-9]\{1,\}/_/g' -e 's/^_//' -e 's/_$//')
  case "$id_suffix" in [a-z]*) ;; *) id_suffix="app_$id_suffix" ;; esac
fi
if [ -n "$id_suffix" ] && ! [[ $id_suffix =~ ^[a-z][a-z0-9_]*$ ]]; then
  echo "SUFFIX must start with a lowercase letter and use only a-z, 0-9 and _: '$id_suffix'" >&2; exit 2
fi
if [ -n "$out_dir" ]; then
  case "$out_dir" in /*) ;; *) out_dir="$CALLER_DIR/$out_dir" ;; esac
fi

# Fall back to the usual JDK 17 / SDK locations only if nothing is configured.
if [ -z "${JAVA_HOME:-}" ] && ! command -v java >/dev/null 2>&1 \
   && [ -x /usr/lib/jvm/java-17-openjdk-amd64/bin/java ]; then
  export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
fi
if [ -z "${ANDROID_HOME:-}" ] && [ -d "$HOME/Android/Sdk" ]; then
  export ANDROID_HOME="$HOME/Android/Sdk"
fi

cd "$PROJECT_DIR"
[ -x ./gradlew ] || chmod +x ./gradlew
props=("-PapkName=$name" "-PappIcon=$icon" "-PidSuffix=$id_suffix")
app_id="com.qmedia.speedplayer${id_suffix:+.$id_suffix}"

apk=""
case "$cmd" in
  debug)   ./gradlew "${props[@]}" assembleDebug;   apk="app/build/outputs/apk/debug/$name.apk" ;;
  release) ./gradlew "${props[@]}" assembleRelease; apk="app/build/outputs/apk/release/$name.apk" ;;
  install) ./gradlew "${props[@]}" installDebug ;;
  compile) ./gradlew "${props[@]}" compileDebugJavaWithJavac ;;
  lint)    ./gradlew "${props[@]}" lintDebug
           echo "Lint report: $PROJECT_DIR/app/build/reports/lint-results-debug.html" ;;
  icons)   python3 design/make_icons.py; exit 0 ;;
  clean)   ./gradlew clean; exit 0 ;;
  *) echo "Unknown command: $cmd" >&2; usage >&2; exit 2 ;;
esac

echo "Name: $name   Icon: $icon (${ICON_NAMES[$icon]})   App id: $app_id"
if [ -n "$apk" ]; then
  [ -f "$apk" ] || { echo "Build finished but APK not found at $PROJECT_DIR/$apk" >&2; exit 1; }
  echo "APK: $PROJECT_DIR/$apk"
  if [ -n "$out_dir" ]; then
    mkdir -p "$out_dir"
    cp -f "$apk" "$out_dir/"
    echo "Copied to: $out_dir/$(basename "$apk")"
  fi
elif [ -n "$out_dir" ]; then
  echo "Note: -o ignored, '$cmd' does not produce an APK file." >&2
fi
