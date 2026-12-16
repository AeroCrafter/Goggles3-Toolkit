#!/bin/bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
version=8.1.4
checksum=8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac
name="ffmpeg-$version.tar.xz"
cache="$root/.build/ffmpeg"
archive="$cache/$name"
arch_cache="$cache/$version-$(uname -m)"
mkdir -p "$arch_cache"
work="$(mktemp -d "$cache/build.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT

verify_archive() {
    printf '%s  %s\n' "$checksum" "$1" | shasum -a 256 --check --status
}

if [[ ! -f "$archive" ]] || ! verify_archive "$archive"; then
    curl --fail --location --silent --show-error --retry 2 \
        --output "$work/$name" "https://ffmpeg.org/releases/$name"
    verify_archive "$work/$name"
    mv "$work/$name" "$archive"
fi

recipe="$(shasum -a 256 "$root/scripts/build-decoder.sh" | cut -d ' ' -f 1)"
if [[ ! -x "$arch_cache/ffmpeg" || ! -f "$arch_cache/recipe" || "$(cat "$arch_cache/recipe")" != "$recipe" ]]; then
    tar -xJf "$archive" -C "$work"
    (
        cd "$work/ffmpeg-$version"
        export MACOSX_DEPLOYMENT_TARGET=14.0
        ./configure \
            --disable-everything --disable-autodetect --disable-network --disable-doc \
            --disable-debug --disable-x86asm --disable-ffplay --disable-ffprobe \
            --disable-shared --enable-static --enable-ffmpeg \
            --enable-demuxer=h264,mjpeg --enable-parser=h264,mjpeg --enable-decoder=h264,mjpeg \
            --enable-encoder=rawvideo --enable-muxer=rawvideo --enable-protocol=pipe \
            --enable-filter=scale,format,null,trim
        jobs="$(sysctl -n hw.logicalcpu)"
        if (( jobs > 12 )); then jobs=12; fi
        make -j "$jobs" ffmpeg
    )
    install -m 755 "$work/ffmpeg-$version/ffmpeg" "$work/g3-video-decoder"
    mv "$work/g3-video-decoder" "$arch_cache/ffmpeg"
    printf '%s\n' "$recipe" > "$arch_cache/recipe"
fi

install -m 755 "$arch_cache/ffmpeg" "$1"
mkdir -p "$2"
install -m 644 "$archive" "$2/$name"
tar -xOf "$archive" "ffmpeg-$version/COPYING.LGPLv2.1" > "$2/COPYING.LGPLv2.1"
install -m 644 "$root/scripts/build-decoder.sh" "$2/build-decoder.sh"
