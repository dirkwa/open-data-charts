#!/bin/bash
# Uploads the built unit assets named as arguments to the release $RELEASE.
# An asset the release already holds is never replaced: the served index may
# list it, and a replacement that fails halfway would leave it missing. A
# rebuild of the same version need not give the same bytes, so where the
# released copy differs it takes the built file's place, and the index
# describes the asset that is served.
set -euo pipefail
release_id=$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$RELEASE" --jq .id)
listing=$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases/$release_id/assets?per_page=100" \
  --jq '.[] | "\(.name) \(.digest // "-") \(.state) \(.id)"')
declare -A released
while read -r name digest state id; do
  [ -n "$name" ] || continue
  if [ "$state" = uploaded ]; then
    released[$name]=$digest
  else
    # An upload cut off midway: no index lists it, and it blocks its name.
    gh api -X DELETE "repos/$GITHUB_REPOSITORY/releases/assets/$id"
  fi
done <<<"$listing"
new=()
for file in "$@"; do
  name=$(basename "$file")
  if [ -z "${released[$name]+set}" ]; then
    new+=("$file")
  elif [ "${released[$name]}" != "sha256:$(sha256sum "$file" | cut -d' ' -f1)" ]; then
    bash "$(dirname "$0")/retry.sh" gh release download "$RELEASE" --pattern "$name" --dir "$(dirname "$file")" --clobber
  fi
done
if [ ${#new[@]} -gt 0 ]; then
  gh release upload "$RELEASE" "${new[@]}"
fi
