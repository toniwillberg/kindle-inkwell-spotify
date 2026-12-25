#!/bin/sh
# Runs all tests against a simulated Kindle, Spotify and speakers. Linux only.
set -e
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/kindle-spotify" PYTHONDONTWRITEBYTECODE=1
for t in remote cast dash player; do echo "== $t"; python3 tests/test_$t.py; done
echo "ALL TESTS PASSED"
