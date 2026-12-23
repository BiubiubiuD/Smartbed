#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
javac -d "$OUT" src/main/java/local/smartbed/Protocol.java tests/local/smartbed/ProtocolTest.java
java -cp "$OUT" local.smartbed.ProtocolTest
