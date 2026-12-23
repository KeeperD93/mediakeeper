#!/bin/sh
# Prints the tag that the version of a checkout still has to get, and nothing once it is out.
#
#     sh .github/scripts/version-to-come.sh FOLDER
#
# From the pull request that names a version until its tag, what would refuse it can still be
# fixed. A tag never moves: refused later, the version could only come out under the next number.
# Read in the code rather than in the title of the pull request, which can change once its checks ran.
set -eu

version=$(sed -n 's/^APP_VERSION = "\([^"]*\)".*/\1/p' "$1/backend/api/changelog.py")
if [ -z "$version" ]; then
  echo "::error::No version in $1/backend/api/changelog.py." >&2
  exit 1
fi

found=0
git ls-remote --exit-code origin "refs/tags/v$version" >/dev/null || found=$?
case $found in
0) ;;
2) echo "v$version" ;; # What git answers when the tag does not exist.
*)
  echo "::error::GitHub does not tell whether v$version has its tag." >&2
  exit 1
  ;;
esac
