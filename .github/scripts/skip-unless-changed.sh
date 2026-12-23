#!/bin/sh
# Tells a workflow whether a pull request changes the files its jobs check.
#
#     sh .github/scripts/skip-unless-changed.sh PATH...
#
# Writes "skip=true" only when none of them changed for sure. Any doubt runs the jobs: another
# event, a history too short to hold both parents of the merge commit, an error of git.
# Needs a checkout with "fetch-depth: 2". PATH is a git pathspec: a folder covers all it holds.

if [ "$GITHUB_EVENT_NAME" = pull_request ] &&
  git rev-parse --verify --quiet HEAD^2 >/dev/null &&
  git diff --quiet HEAD^1 HEAD -- .github/scripts "$@"; then
  echo "No change in: $*"
  echo "skip=true" >>"$GITHUB_OUTPUT"
else
  echo "The jobs run."
fi
