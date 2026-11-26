#!/usr/bin/env bash
set -euo pipefail

if [[ ! -f RelatedbSpike.sln ]]; then
    printf 'Run this script from spikes/relatedb.\n' >&2
    exit 1
fi

version=1.3.0
package="Relate.Net.${version}.nupkg"
expected_sha256=6b07d9c960f961f820ec653e266570f769cfe14dca3d17f966983cfed91e91e8
feed_dir=.packages/relatedb
destination="${feed_dir}/${package}"
url="https://github.com/relatedb/relate/releases/download/v${version}/${package}"

mkdir -p "$feed_dir"

if [[ -f "$destination" ]] &&
    printf '%s  %s\n' "$expected_sha256" "$destination" | sha256sum --check --status; then
    printf 'Using verified Relatedb package %s\n' "$destination"
    exit 0
fi

temporary_file="$(mktemp)"
trap 'rm -f "$temporary_file"' EXIT

curl --fail --location --silent --show-error --retry 3 "$url" --output "$temporary_file"
if ! printf '%s  %s\n' "$expected_sha256" "$temporary_file" | sha256sum --check --status; then
    printf 'Checksum verification failed for %s\n' "$package" >&2
    exit 1
fi

mv -- "$temporary_file" "$destination"
trap - EXIT
printf 'Prepared verified Relatedb package %s\n' "$destination"
