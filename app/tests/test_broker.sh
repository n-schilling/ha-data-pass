#!/bin/bash
# The app against a real Mosquitto broker (CI job "Against a real MQTT broker";
# the broker answers as "broker" on the test network). Check the discovery
# messages and the states the app publishes. Drop the file with the job when
# the app has no MQTT.
set -u
echo "FAIL  no broker test yet"
exit 1
