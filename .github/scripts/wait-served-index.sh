#!/usr/bin/env bash
# Waits until Pages serves the index just deployed (its sha256), so the next
# run, which may start seconds later, starts from that one and not from a
# copy Pages has not replaced yet. Usage: wait-served-index.sh EXPECTED
set -euo pipefail
expected=$1
attempts=${SERVED_INDEX_ATTEMPTS:-60}
wait_s=${SERVED_INDEX_WAIT_S:-10}
request_s=20
for ((i = 1; i <= attempts; i++)); do
  status=$(curl -sSL --retry 3 --max-time "$request_s" -o served.json -w '%{http_code}' "$PAGES_URL/open-data-index.json?run=$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT-$i") || status=000
  if [ "$status" = 200 ] && [ "$(sha256sum served.json | cut -c1-64)" = "$expected" ]; then
    exit 0
  fi
  [ "$i" -lt "$attempts" ] && sleep "$wait_s"
done
echo "::error::Pages still serves another index than the one deployed."
exit 1
