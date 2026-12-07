#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/macos/common.sh
fixtures="$PWD/build/macos-verification/fixtures"
mkdir -p "$fixtures"
fetch_checked https://fate-suite.ffmpeg.org/mov/dovi-p5.mp4 \
    "$fixtures/dovi-p5.mp4" 11fe599fd77e31e26fbf855bae1cd9931df9f261a0a7b1dce9fad9b236677c4b
fetch_checked https://fate-suite.ffmpeg.org/hevc/dv84.mov \
    "$fixtures/dv84.mov" aaa9289a9755eaebd9962204f24a6acf8a19ff104657a3a79b6b1fa672993721
QT_QPA_PLATFORM=offscreen PYTHONPATH="$PWD" "${TVCONVERTER_PYTHON:-python3}" scripts/macos/verify.py \
    "${1:-dist/macos-$(uname -m)/TVConverter.app}" "$fixtures"
