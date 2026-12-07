# Build and publish the macOS release

The release targets Intel and Apple Silicon on macOS 14 or later. Use a physical Intel or Apple Silicon Mac with Metal and VideoToolbox access, the macOS SDK and command-line tools, and Python 3.12.16. The media build pins upstream sources and separate pinned Intel and Apple Silicon dependency packages. It bundles the libraries it actually loads. No separately installed FFmpeg, Vulkan SDK, or Homebrew packages are needed at runtime.

## Local build and verification

From the repository root, using the pinned Python interpreter:

```sh
python3 -m venv build/macos-python
build/macos-python/bin/python -m pip install --no-deps -r scripts/macos/python.lock
export TVCONVERTER_PYTHON="$PWD/build/macos-python/bin/python"
QT_QPA_PLATFORM=offscreen "$TVCONVERTER_PYTHON" -m unittest discover -s tests -v
scripts/macos/build.sh
scripts/macos/verify.sh
```

Build natively on each architecture, using an interpreter of that architecture. The ZIP names use `arm64` for Apple Silicon and `x86_64` for Intel. Intel HEVC hardware encoding is optional, with a CPU fallback. Dolby Vision conversion requires a working Metal GPU.

The app is at `dist/macos-<architecture>/TVConverter.app`. A build without a Developer ID identity is ad hoc signed for local testing. The verification script downloads two checksum-pinned FFmpeg FATE clips and uses the packaged binaries through the app's conversion code. It checks Dolby Vision profile 5 to HDR10, profile 8 metadata removal, DTS and TrueHD to E-AC-3, 720p resize, and 10-bit HEVC through libx265 and VideoToolbox when hardware encoding is available. The tests check pause, resume, cancellation, and shutdown safeguards separately without requesting a shutdown.

## Maintainer release workflow

1. Configure a dedicated GitHub Actions runner for each architecture with the labels `self-hosted`, `macOS`, `tvconverter-release`, and either `ARM64` or `X64`. Install the GitHub CLI and make it available on the runner's PATH. Restrict release tags and access to this runner to trusted maintainers. Use the `macos-release` GitHub environment with approval and ref protection for `mac-v*` tags.
2. Configure the environment secrets `DEVELOPER_ID_P12_BASE64`, `DEVELOPER_ID_P12_PASSWORD`, and `NOTARY_API_KEY_BASE64`. Set the environment variables `DEVELOPER_ID_IDENTITY`, `NOTARY_KEY_ID`, and `NOTARY_ISSUER_ID`. The p12 must contain a Developer ID Application certificate and private key. The notary key is an App Store Connect team API key.
3. Create a new `mac-vMAJOR.MINOR.PATCH` tag at the reviewed commit and dispatch `gh workflow run macos-release.yml --ref <tag>`. This tag convention keeps the existing Windows release workflow independent. The macOS workflow runs Windows tests, builds from the tag, verifies the media conversions, and creates a draft with the signed, notarized, stapled ZIP, source archive, and checksums.
4. Download and extract the draft ZIP on clean Intel and Apple Silicon Macs with macOS 14 and no external FFmpeg or Vulkan tools. Check the SHA-256 digest, verify the ticket with `xcrun stapler validate TVConverter.app` and Gatekeeper with `spctl --assess --type execute --verbose TVConverter.app`, and open it from Finder. Run representative conversions, test pause and resume, and cancel the shutdown countdown to verify the UI safely. Publish the draft after those checks pass. Collect physical Samsung TV playback feedback after publication.

For a manual maintainer release, set `TVCONVERTER_CODESIGN_IDENTITY` to the Developer ID Application identity before building. Then run `scripts/macos/notarize.sh --keychain-profile <profile>` using an existing `notarytool` credential profile. The script creates the upload ZIP only after notarization and Gatekeeper checks pass.

## Corresponding source

Attach the media source archive alongside the ZIP and retain the exact release tag. The archive includes upstream FFmpeg, x265 and libplacebo source archives, the build scripts, and the exact conda-forge recipes, patches, and notices for the libraries present in the app. The app contains those notices under `Contents/Resources/ThirdParty`. See [third-party notices](../THIRD_PARTY_NOTICES.md) for the remaining source links.
