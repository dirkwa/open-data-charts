#!/bin/sh
# Replaces the asset $1 in the release $RELEASE with the uploaded
# next-$1. Asset names are unique in a release, so the old asset steps aside
# as old-$1, the new one takes its name and only then is the old one
# deleted, so at every step $1 or old-$1 is there to download (regions list
# both). A run cut off midway leaves old-$1, which the next run puts back
# or drops. With "recover" as $2, a staged upload that never completed is
# dropped and the old asset kept.
set -eu
name="$1"
mode="${2:-}"
release_id=$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$RELEASE" --jq .id)
asset() {
  gh api --paginate "repos/$GITHUB_REPOSITORY/releases/$release_id/assets?per_page=100" \
    --jq ".[] | select(.name == \"$1\") | \"\(.id) \(.state) \(.size)\""
}
rename() {
  gh api -X PATCH "repos/$GITHUB_REPOSITORY/releases/assets/$1" -f name="$2" >/dev/null
}
delete() {
  gh api -X DELETE "repos/$GITHUB_REPOSITORY/releases/assets/$1"
}
old=$(asset "$name" | cut -d' ' -f1)
aside=$(asset "old-$name" | cut -d' ' -f1)
if [ -n "$aside" ]; then
  if [ -n "$old" ]; then
    delete "$aside"
  else
    rename "$aside" "$name"
    old="$aside"
  fi
fi
read -r staged state size <<STAGED
$(asset "next-$name")
STAGED
[ -n "$staged" ] || { echo "next-$name is not in the release" >&2; exit 1; }
if [ "$state" != uploaded ] || [ "$size" -eq 0 ]; then
  delete "$staged"
  [ "$mode" = recover ] && exit 0
  echo "next-$name did not upload completely" >&2
  exit 1
fi
if [ -n "$old" ]; then
  rename "$old" "old-$name"
  if ! rename "$staged" "$name"; then
    rename "$old" "$name"
    exit 1
  fi
  delete "$old"
else
  rename "$staged" "$name"
fi
