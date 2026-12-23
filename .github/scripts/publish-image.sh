#!/bin/sh
# Publishes images already built and tested, under one or several names. Nothing is built.
#
#     sh .github/scripts/publish-image.sh "REPOSITORY:TAG REPOSITORY:TAG" LAYOUT...
#
# LAYOUT is a folder in the OCI layout, one for each architecture. The names then give the
# very manifests of these folders: this is checked once they are online.
set -eu

names=$1
shift

# The manifests of an image index, without the attestations that go with them.
platforms() {
  jq -r '.manifests[] | select(.platform.os != "unknown") | "\(.platform.os)/\(.platform.architecture) \(.digest)"'
}

tested=$(for layout; do
  index=$(jq -r '.manifests[0].digest' "$layout/index.json")
  platforms <"$layout/blobs/sha256/${index#sha256:}"
done | sort)
echo "Tested:"
echo "$tested"

for layout; do
  set -- "$@" "oci-layout://$(cd "$layout" && pwd)@$(jq -r '.manifests[0].digest' "$layout/index.json")"
  shift
done
for name in $names; do
  set -- --tag "$name" "$@"
done
docker buildx imagetools create "$@"

for name in $names; do
  published=$(docker buildx imagetools inspect --raw "$name" | platforms | sort)
  if [ "$published" != "$tested" ]; then
    echo "::error::$name is not what was tested:"
    echo "$published"
    exit 1
  fi
  echo "$name is online, as tested."
done
