#!/usr/bin/env bash
# Runs a command up to RETRY_ATTEMPTS times, waiting longer after each
# failure: a dropped connection to ghcr.io or the release storage otherwise
# fails a whole job, and with it the run's publish. A real failure (an image
# or asset that is gone) still fails after the last attempt.
set -u
attempts=${RETRY_ATTEMPTS:-3}
wait=${RETRY_WAIT_S:-15}
for attempt in $(seq 1 "$attempts"); do
  "$@" && exit 0
  status=$?
  if [ "$attempt" -lt "$attempts" ]; then
    echo "::warning::attempt $attempt of $attempts failed (exit $status): $*"
    sleep $((wait * attempt))
  fi
done
echo "::error::failed $attempts times (exit $status): $*"
exit "$status"
