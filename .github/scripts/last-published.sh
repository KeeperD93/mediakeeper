#!/bin/sh
# Prints the tag of the last published version, pre-releases included: what an update
# starts from. Needs GH_TOKEN; fails when there is none, rather than test nothing.
#
# To change before the first version that has pre-releases after a stable one (1.1.0, once
# 1.0.0 is out): the people on ":latest" then jump from stable to stable, and this still gives
# the last pre-release. The update will have to be tried from the last stable version too
# (gh release list --exclude-pre-releases), in image.yml and backend.yml, and that version
# scanned by image-scan.yml.

tag="$(gh release list --exclude-drafts --limit 1 --json tagName --jq '.[].tagName')" || exit 1
if [ -z "$tag" ]; then
  echo "::error::No published version in $GITHUB_REPOSITORY." >&2
  exit 1
fi
echo "$tag"
