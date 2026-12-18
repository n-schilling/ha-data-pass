#!/bin/bash
# Tests of the app inside the built image (CI: "Build and test", per
# architecture; locally: scripts/check.sh):
#   docker run --rm --network none -v "$PWD/tests:/tests:ro" --entrypoint bash <image> /tests/test_app.sh
# Replace external programs with stubs in tests/stubs and answer from
# tests/fixtures; everything runs on made-up data.
set -u
FAILED=0

expect() {
    local name=$1 got=$2 want=$3
    if [[ "${got}" == "${want}" ]]; then
        echo "ok    ${name}"
    else
        echo "FAIL  ${name}: got '${got}', want '${want}'"
        FAILED=1
    fi
}

expect "the image knows its version" "${APP_VERSION:+set}" "set"
expect "the shared stylesheet is in place" \
    "$(test -s /usr/local/share/ha-app/ha.css && echo yes)" "yes"

exit "${FAILED}"
