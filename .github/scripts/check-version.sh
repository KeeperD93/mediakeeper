#!/bin/sh
# Refuses to publish a version that has no git tag, or that is published already: its image
# and its notes never change. Any doubt refuses.
#
#     sh .github/scripts/check-version.sh v1.2.3
#
# Needs GH_TOKEN, and a clone of the repository. A version whose publication stopped before its
# GitHub Release is not published yet: it can be tried again.
set -eu

tag=$1
refuse() {
  echo "::error::$1 Nothing is published." >&2
  exit 1
}

case "$tag" in
*[!0-9A-Za-z.-]*) refuse "'$tag' is no version." ;;
esac
echo "$tag" | grep -qxE 'v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?' ||
  refuse "'$tag' is no version: v1.2.3 or v1.2.3-rc.1 is one, written without its v when typed by hand."
git ls-remote --exit-code origin "refs/tags/$tag" >/dev/null ||
  refuse "$tag has no git tag on GitHub, or GitHub does not answer."
published=$(gh release list --limit 1000 --json tagName --jq '.[].tagName') ||
  refuse "GitHub does not tell which versions are published."
if echo "$published" | grep -qxF "$tag"; then
  refuse "$tag is published already: its fixes go in the next version."
fi
echo "$tag can be published."
