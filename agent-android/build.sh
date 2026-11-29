#!/usr/bin/env bash
set -euo pipefail
: "${ANDROID_HOME:?Set ANDROID_HOME to an SDK containing platforms/android-34 and build-tools/34.0.0}"
: "${SIGNING_DIR:?Set SIGNING_DIR to a private directory for the APK signing identity}"
if [[ $# != 2 ]]; then echo "Usage: build.sh WORK_DIR OUTPUT_APK" >&2; exit 2; fi
umask 077
src="$(cd "$(dirname "$0")" && pwd)/src/main"
mkdir -p "$1" "$SIGNING_DIR" "$(dirname "$2")"
work="$(cd "$1" && pwd)"
build="$(mktemp -d "$work/build.XXXXXXXX")"
trap 'rm -rf "$build"' EXIT
tools="$ANDROID_HOME/build-tools/34.0.0"
platform="$ANDROID_HOME/platforms/android-34/android.jar"
mkdir -p "$build"/{classes,dex}
"$tools/aapt2" compile --dir "$src/res" -o "$build/resources.zip"
"$tools/aapt2" link -o "$build/base.apk" -I "$platform" --manifest "$src/AndroidManifest.xml" "$build/resources.zip"
find "$src/java" -name '*.java' | sort > "$build/sources"
javac --release 8 -encoding UTF-8 -classpath "$platform" -d "$build/classes" @"$build/sources"
jar cf "$build/classes.jar" -C "$build/classes" .
"$tools/d8" --min-api 26 --lib "$platform" --output "$build/dex" "$build/classes.jar"
(cd "$build/dex" && zip -q -0 "$build/base.apk" classes.dex)
"$tools/zipalign" -f 4 "$build/base.apk" "$build/aligned.apk"
if [[ ! -e "$SIGNING_DIR/release.p12" ]]; then
    openssl rand -base64 40 > "$SIGNING_DIR/pass"
    keytool -genkeypair -keystore "$SIGNING_DIR/release.p12" -storepass:file "$SIGNING_DIR/pass" -alias personal-agent -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=Personal Agent Android" >/dev/null
fi
"$tools/apksigner" sign --ks "$SIGNING_DIR/release.p12" --ks-pass "file:$SIGNING_DIR/pass" --v4-signing-enabled false --out "$build/signed.apk" "$build/aligned.apk"
"$tools/apksigner" verify --verbose "$build/signed.apk"
install -m 0644 "$build/signed.apk" "$2"
