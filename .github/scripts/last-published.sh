#!/bin/sh
# Prints the tag of the last published version, pre-releases included: what an update
# starts from. Needs GH_TOKEN; fails when there is none, rather than test nothing.

tag="$(gh release list --exclude-drafts --limit 1 --json tagName --jq '.[].tagName')" || exit 1
if [ -z "$tag" ]; then
  echo "::error::No published version in $GITHUB_REPOSITORY." >&2
  exit 1
fi
echo "$tag"
