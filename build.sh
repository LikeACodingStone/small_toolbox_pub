#!/usr/bin/env bash
# Build Weblink from any directory (also works through a symlink on PATH).
#
# Usage: build.sh [command] [-o DIR]
#   debug    (default) assembleDebug           -> app/build/outputs/apk/debug/Weblink.apk
#   release  assembleRelease (unsigned)        -> app/build/outputs/apk/release/Weblink.apk
#   compile  Java compile check only (fast)
#   test     unit tests
#   lint     lintDebug
#   check    assembleDebug + lintDebug
#   install  installDebug on the connected device (adb)
#   clean    remove build outputs
#   -o DIR   copy the built APK into DIR (relative to where you ran the script)
#
# Assumes JDK 17 and the Android SDK are already set up (JAVA_HOME or java on
# PATH; ANDROID_HOME or sdk.dir in local.properties).
set -euo pipefail

usage() { sed -n '2,16p' "$SCRIPT" | sed 's/^# \{0,1\}//'; }

SCRIPT="$(readlink -f "${BASH_SOURCE[0]}")"
PROJECT_DIR="$(dirname "$SCRIPT")"
CALLER_DIR="$(pwd)"

cmd="debug"
out_dir=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o|--out) [ $# -ge 2 ] || { echo "Missing DIR after $1" >&2; exit 2; }
              out_dir="$2"; shift 2 ;;
    -h|--help|help) usage; exit 0 ;;
    -*) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    *)  cmd="$1"; shift ;;
  esac
done
if [ -n "$out_dir" ]; then
  case "$out_dir" in /*) ;; *) out_dir="$CALLER_DIR/$out_dir" ;; esac
fi

# Fall back to the usual JDK 17 places only if nothing is configured.
if [ -z "${JAVA_HOME:-}" ] && ! command -v java >/dev/null 2>&1; then
  for jdk in /usr/lib/jvm/java-17-openjdk-amd64 "$HOME/Android/jdk17"; do
    if [ -x "$jdk/bin/java" ]; then export JAVA_HOME="$jdk"; break; fi
  done
fi
if [ -z "${ANDROID_HOME:-}" ] && [ -d "$HOME/Android/Sdk" ]; then
  export ANDROID_HOME="$HOME/Android/Sdk"
fi

cd "$PROJECT_DIR"
[ -x ./gradlew ] || chmod +x ./gradlew

apk=""
case "$cmd" in
  debug)   ./gradlew assembleDebug;            apk="app/build/outputs/apk/debug/Weblink.apk" ;;
  release) ./gradlew assembleRelease;          apk="app/build/outputs/apk/release/Weblink.apk" ;;
  check)   ./gradlew assembleDebug lintDebug;  apk="app/build/outputs/apk/debug/Weblink.apk" ;;
  compile) ./gradlew compileDebugJavaWithJavac ;;
  test)    ./gradlew testDebugUnitTest ;;
  lint)    ./gradlew lintDebug
           echo "Lint report: $PROJECT_DIR/app/build/reports/lint-results-debug.html" ;;
  install) ./gradlew installDebug ;;
  clean)   ./gradlew clean ;;
  *) echo "Unknown command: $cmd" >&2; usage >&2; exit 2 ;;
esac

if [ -n "$apk" ]; then
  [ -f "$apk" ] || { echo "Build finished but APK not found at $PROJECT_DIR/$apk" >&2; exit 1; }
  echo "APK: $PROJECT_DIR/$apk"
  if [ -n "$out_dir" ]; then
    mkdir -p "$out_dir"
    cp -f "$apk" "$out_dir/"
    echo "Copied to: $out_dir/$(basename "$apk")"
  fi
elif [ -n "$out_dir" ]; then
  echo "Note: -o ignored, '$cmd' does not produce an APK." >&2
fi
