#!/usr/bin/env bash
# Copies the integration to a Home Assistant OS host and restarts Home Assistant.
# For a test installation; users install releases.
#
#   scripts/deploy.sh <ssh-host> [ssh options...]
set -euo pipefail
cd "$(dirname "$0")/.."

host=${1:?usage: scripts/deploy.sh <ssh-host> [ssh options...]}
shift
target=/mnt/data/supervisor/homeassistant/custom_components

commit=$(git rev-parse --short=12 HEAD)
if ! git diff --quiet HEAD -- custom_components || [ -n "$(git ls-files --others --exclude-standard custom_components)" ]; then
  commit="$commit-dirty"
fi

echo "Deploying $commit to $host"
# Unpacked beside the old folder and then swapped, so files removed or renamed
# since the last deployment do not stay behind. COPYFILE_DISABLE keeps macOS from
# adding ._* files
COPYFILE_DISABLE=1 tar -C custom_components --exclude __pycache__ -cf - data_pass |
  ssh "$@" "$host" "set -e; rm -rf $target/.data_pass.new; mkdir -p $target/.data_pass.new
    tar -C $target/.data_pass.new -xf -
    find $target/.data_pass.new -name '._*' -delete
    rm -rf $target/data_pass
    mv $target/.data_pass.new/data_pass $target/data_pass
    rmdir $target/.data_pass.new
    docker exec hassio_cli ha core restart"
