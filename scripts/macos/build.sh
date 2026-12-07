#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
root="$PWD"
arch="$(uname -m)"
case "$arch" in
    arm64)
        platform=osx-arm64
        bootstrap_archive=bd5b8d3f151c3ad2d92f0fb918806543d713c7f67895c020db4041097a7f004d
        bootstrap_binary=aa23d0e01d6f492f43aa86720c0f4c8db91978b81f8af46a852f6c4fcf6737d5
        ;;
    x86_64)
        platform=osx-64
        bootstrap_archive=49c2375bc7553287404f3e348494f3dc7f7987bcd99fe996d2099a654b384b95
        bootstrap_binary=d61b4b752be3464e7162688f568327888cd826c5ec14462e44f42816660e77fd
        ;;
    *) echo "Unsupported architecture: $arch" >&2; exit 1 ;;
esac
export MACOSX_DEPLOYMENT_TARGET=14.0
work="$root/build/macos-release-$arch"
downloads="$work/downloads"
sources="$work/sources"
prefix="$work/deps"
ffmpeg_build="$work/ffmpeg"
media_lock="$root/scripts/macos/media-$platform.lock"
python="${TVCONVERTER_PYTHON:-python3}"
output="$root/dist/macos-$arch"
version="${TVCONVERTER_VERSION:-0.0.0}"
source scripts/macos/common.sh

if [[ "$(uname -s)" != Darwin || "$(sw_vers -productVersion | cut -d. -f1)" -lt 14 ]]; then
    echo "The macOS build requires an Intel or Apple Silicon Mac and macOS 14 or later." >&2
    exit 1
fi
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Set TVCONVERTER_VERSION to a numeric major.minor.patch version." >&2
    exit 1
fi

"$python" - "$root/scripts/macos/python.lock" <<'PY'
from importlib.metadata import version
from pathlib import Path
import sys

if sys.version_info[:3] != (3, 12, 16):
    sys.exit("Use Python 3.12.16 for this build.")
for requirement in Path(sys.argv[1]).read_text().splitlines():
    name, expected = requirement.split("==")
    if version(name) != expected:
        sys.exit(f"Install the pinned build dependencies: {requirement}")
PY

mkdir -p "$downloads" "$sources" "$ffmpeg_build" "$output"
if [[ ! -x "$work/bin/micromamba" ]]; then
    fetch_checked https://micro.mamba.pm/api/micromamba/$platform/2.3.3 \
        "$downloads/micromamba.tar.bz2" "$bootstrap_archive"
    tar -xjf "$downloads/micromamba.tar.bz2" -C "$work" bin/micromamba
fi
printf '%s  %s\n' "$bootstrap_binary" \
    "$work/bin/micromamba" | shasum -a 256 -c -

export MAMBA_ROOT_PREFIX="$work/mamba"
if ! cmp -s "$media_lock" "$prefix/.tvconverter-media.lock"; then
    if [[ -d "$prefix/conda-meta" ]]; then
        "$work/bin/micromamba" env remove --yes --prefix "$prefix"
    fi
    "$work/bin/micromamba" create --yes --prefix "$prefix" --file "$media_lock"
    for archive in "$MAMBA_ROOT_PREFIX"/pkgs/*.conda; do
        filename="${archive##*/}"
        hash="$(awk -F '#' -v filename="/$filename" 'index($1, filename) {print $2}' "$media_lock")"
        [[ -n "$hash" ]] || continue
        printf '%s  %s\n' "$hash" "$archive" | shasum -a 256 -c -
    done
    cp "$media_lock" "$prefix/.tvconverter-media.lock"
fi
while IFS= read -r entry; do
    [[ "$entry" = https://* ]] || continue
    filename="${entry%#*}"
    [[ -f "$MAMBA_ROOT_PREFIX/pkgs/${filename##*/}" ]] || {
        echo "Missing locked package archive: $filename" >&2
        exit 1
    }
done < "$media_lock"

fetch_checked https://ffmpeg.org/releases/ffmpeg-7.1.6.tar.xz \
    "$downloads/ffmpeg-7.1.6.tar.xz" d1406dea139dba8b99409d78222272fe25fe30cc5dad7e11c70874f45e4ed17f
fetch_checked https://codeload.github.com/KhronosGroup/Vulkan-Headers/tar.gz/refs/tags/v1.3.296 \
    "$downloads/vulkan-headers-1.3.296.tar.gz" e204e0b3c19f622d197df945737f5db913d6621830999b8578d34e80a7c90585
fetch_checked https://bitbucket.org/multicoreware/x265_git/downloads/x265_3.5.tar.gz \
    "$downloads/x265-3.5.tar.gz" e70a3335cacacbba0b3a20ec6fecd6783932288ebc8163ad74bcc9606477cae8
fetch_checked https://codeload.github.com/haasn/libplacebo/tar.gz/refs/tags/v7.387.0 \
    "$downloads/libplacebo-7.387.0.tar.gz" f9e62d3774a9c4cfd198ec3abaa88294aaade2e31c04d5ab02bcf4abc98b1df5
fetch_checked https://raw.githubusercontent.com/qt/qtbase/v6.8.3/LICENSES/LGPL-3.0-only.txt \
    "$downloads/qt-lgpl-3.0.txt" da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768
tar -xJf "$downloads/ffmpeg-7.1.6.tar.xz" -C "$sources"
tar -xzf "$downloads/vulkan-headers-1.3.296.tar.gz" -C "$sources"

(
    cd "$ffmpeg_build"
    export PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig"
    export PKG_CONFIG_PATH=
    "$sources/ffmpeg-7.1.6/configure" --cc=clang --enable-gpl --enable-version3 \
        --disable-autodetect --disable-doc --disable-ffplay --enable-libx265 --enable-libplacebo \
        --enable-vulkan --enable-libshaderc --enable-videotoolbox --enable-audiotoolbox \
        --disable-x86asm --enable-zlib --enable-bzlib --pkg-config="$prefix/bin/pkg-config" \
        --extra-cflags="-mmacosx-version-min=14.0 -I$sources/Vulkan-Headers-1.3.296/include -I$prefix/include" \
        --extra-ldflags="-mmacosx-version-min=14.0 -L$prefix/lib -Wl,-rpath,@loader_path/../Frameworks -Wl,-headerpad_max_install_names"
    make -j"$(sysctl -n hw.ncpu)" ffmpeg ffprobe
)

export PYINSTALLER_CONFIG_DIR="$work/pyinstaller-cache"
signing_args=()
if [[ -n "${TVCONVERTER_CODESIGN_IDENTITY:-}" ]]; then
    signing_args=(--codesign-identity "$TVCONVERTER_CODESIGN_IDENTITY")
fi
"$python" -m PyInstaller --noconfirm --windowed --name TVConverter \
    --osx-bundle-identifier io.github.bozcan.samsung-tv-converter --target-arch "$arch" \
    --distpath "$output" --workpath "$work/pyinstaller" --specpath "$work" \
    ${signing_args[@]+"${signing_args[@]}"} app.py

app="$output/TVConverter.app"
contents="$app/Contents"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $version" "$contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleVersion string $version" "$contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :LSMinimumSystemVersion 14.0' "$contents/Info.plist" 2>/dev/null ||
    /usr/libexec/PlistBuddy -c 'Add :LSMinimumSystemVersion string 14.0' "$contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Add :NSAppleEventsUsageDescription string Request shutdown after an opted-in conversion queue completes.' \
    "$contents/Info.plist"
"$python" scripts/macos/stage-media.py "$ffmpeg_build" "$prefix" "$contents" > "$work/bundled-libs.txt"
"$python" scripts/macos/media-notices.py "$prefix" "$MAMBA_ROOT_PREFIX/pkgs" \
    "$contents/Frameworks" "$work/bundled-libs.txt" "$contents/Resources/ThirdParty"
cp LICENSE THIRD_PARTY_NOTICES.md "$contents/Resources/ThirdParty"
cp "$sources/ffmpeg-7.1.6/COPYING.GPLv3" "$contents/Resources/ThirdParty/FFmpeg-GPLv3.txt"
cp "$downloads/qt-lgpl-3.0.txt" "$contents/Resources/ThirdParty/Qt-LGPLv3.txt"
"$python" - "$contents/Resources/ThirdParty" <<'PY'
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys
import sysconfig

notices = Path(sys.argv[1])
shutil.copy2(Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", notices / "Python-LICENSE.txt")
bootloader = distribution("pyinstaller")
license_file = next(path for path in bootloader.files if path.parts[-2:] == ("licenses", "COPYING.txt"))
shutil.copy2(bootloader.locate_file(license_file), notices / "PyInstaller-COPYING.txt")
PY

identity="${TVCONVERTER_CODESIGN_IDENTITY:--}"
if [[ "$identity" != "-" ]]; then
    while IFS= read -r library; do
        codesign --force --timestamp --options runtime --sign "$identity" "$contents/Frameworks/$library"
    done < "$work/bundled-libs.txt"
    codesign --force --timestamp --options runtime --sign "$identity" "$contents/Helpers/ffmpeg" "$contents/Helpers/ffprobe"
    codesign --force --timestamp --options runtime --entitlements scripts/macos/entitlements.plist --sign "$identity" "$app"
else
    codesign --force --sign - "$app"
fi
"$python" scripts/macos/check-bundle.py "$app" "$arch"
codesign --verify --deep --strict "$app"

tar -czf "$output/TVConverter-macOS-$(uname -m)-media-source.tar.gz" \
    -C "$downloads" ffmpeg-7.1.6.tar.xz vulkan-headers-1.3.296.tar.gz x265-3.5.tar.gz libplacebo-7.387.0.tar.gz \
    -C "$contents/Resources" ThirdParty \
    -C "$root" scripts/macos
echo "Build complete: $app"
