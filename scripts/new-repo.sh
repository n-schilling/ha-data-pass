#!/bin/bash
# Copies a skeleton into a new folder and fills in the placeholders, in file
# contents and in file and folder names.
#
# Usage:
#   scripts/new-repo.sh app <target> <repo> <name> <slug>
#   scripts/new-repo.sh integration <target> <repo> <name> <domain> <panel>
#
# Example:
#   scripts/new-repo.sh integration ../ha-door-log ha-door-log "Door Log" door_log door-log
set -euo pipefail
cd "$(dirname "$0")/.."

usage() { sed -n '5,7p' "$0" | sed 's/^# *//' >&2; exit 2; }
(($# >= 2)) || usage
kind=$1 target=$2
case "$kind" in
    app) (($# == 5)) || usage; repo=$3 name=$4 slug=$5 domain="" panel="" ;;
    integration) (($# == 6)) || usage; repo=$3 name=$4 slug="" domain=$5 panel=$6 ;;
    *) usage ;;
esac
if [[ -e "$target" ]]; then
    echo "$target exists; give a new folder" >&2
    exit 1
fi

cp -R "$kind" "$target"
# Values may hold "&", "|" or "\" only escaped for sed
quote() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }
expressions=(-e "s|__REPO__|$(quote "$repo")|g" -e "s|__NAME__|$(quote "$name")|g")
if [[ -n "$slug" ]]; then expressions+=(-e "s|__SLUG__|$(quote "$slug")|g"); fi
if [[ -n "$domain" ]]; then expressions+=(-e "s|__DOMAIN__|$(quote "$domain")|g"); fi
if [[ -n "$panel" ]]; then expressions+=(-e "s|__PANEL__|$(quote "$panel")|g"); fi

# ha.css stays byte for byte identical in every app; LICENSE has no placeholders;
# the PNG icons are binary (placeholders to replace with the real icon)
find "$target" -type f ! -name ha.css ! -name LICENSE ! -name '*.png' -print0 |
    while IFS= read -r -d '' file; do
        sed "${expressions[@]}" "$file" > "$file.new"
        chmod "$(stat -f '%Lp' "$file" 2> /dev/null || stat -c '%a' "$file")" "$file.new"
        mv "$file.new" "$file"
    done
# Rename deepest first, so parents are renamed after their children
find "$target" -depth -name '*__*__*' -print0 |
    while IFS= read -r -d '' path; do
        base=$(basename "$path")
        renamed=$(printf '%s' "$base" | sed "${expressions[@]}")
        if [[ "$renamed" != "$base" ]]; then
            mv "$path" "$(dirname "$path")/$renamed"
        fi
    done

if left=$(grep -rln '__[A-Z]*__' "$target"); then
    echo "Placeholders left in:" >&2
    echo "$left" >&2
    exit 1
fi
echo "Created $target from the $kind skeleton."
