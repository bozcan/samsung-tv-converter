#!/bin/bash
# Shared downloads for the macOS build and verification scripts.

fetch_checked() {
    local url=$1 path=$2 sha256=$3
    if [[ ! -f "$path" ]]; then
        curl --fail --location --silent --show-error --retry 2 "$url" -o "$path.tmp"
        printf '%s  %s\n' "$sha256" "$path.tmp" | shasum -a 256 -c -
        mv "$path.tmp" "$path"
    fi
    printf '%s  %s\n' "$sha256" "$path" | shasum -a 256 -c -
}
