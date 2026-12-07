#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
app="$PWD/dist/macos-$(uname -m)/TVConverter.app"
output="${app%/*}"
zip="$output/TVConverter-macOS-$(uname -m).zip"

if [[ $# -eq 0 ]]; then
    echo "Pass notarytool credentials, e.g. --keychain-profile TVConverter." >&2
    exit 2
fi
codesign --verify --deep --strict "$app"
signature="$(codesign -dv --verbose=4 "$app" 2>&1)"
if ! grep -q '^Authority=Developer ID Application:' <<< "$signature"; then
    echo "Developer ID Application signing is required." >&2
    exit 1
fi

submission="$(mktemp -d)"
trap 'rm -rf "$submission"' EXIT
ditto -c -k --keepParent "$app" "$submission/TVConverter.zip"
xcrun notarytool submit "$submission/TVConverter.zip" "$@" --wait --output-format json > "$submission/result.json"
cat "$submission/result.json"
status="$(/usr/bin/plutil -extract status raw "$submission/result.json")"
if [[ "$status" != Accepted ]]; then
    id="$(/usr/bin/plutil -extract id raw "$submission/result.json")"
    xcrun notarytool log "$id" "$@"
    exit 1
fi
xcrun stapler staple "$app"
xcrun stapler validate "$app"
spctl --assess --type execute --verbose "$app"
ditto -c -k --keepParent "$app" "$submission/stapled.zip"
mv "$submission/stapled.zip" "$zip"
unzip -tq "$zip"
(
    cd "$output"
    shasum -a 256 TVConverter-macOS-$(uname -m).zip TVConverter-macOS-$(uname -m)-media-source.tar.gz > SHA256SUMS-$(uname -m).txt
)
