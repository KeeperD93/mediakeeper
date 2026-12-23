#!/bin/sh
# Judges the scan of an image. What it did not clear stops a version, before its tag as well as
# after, and is only told to any other change: the fix is most often a newer base image, and
# nothing is wrong with the change.
#
#     sh .github/scripts/judge-scan.sh OUTCOME REPORT [TAG_OF_THE_VERSION]
#
# The scanner fails the same way for a vulnerability and for a database that does not answer,
# but only writes its REPORT in the first case.
set -eu

outcome=$1
report=$2
tag=${3:-}

if [ "$outcome" = success ]; then
  echo "No critical or high vulnerability has a fix."
  exit 0
fi

if [ -s "$report" ]; then
  cat "$report"
  told="A critical or high vulnerability of the image has a fix: see the log for the package to update."
else
  told="The image was not scanned: the database of vulnerabilities did not answer, or the scanner failed. Run the job again later."
fi
if [ -n "$tag" ]; then
  echo "::error::$told $tag cannot be published."
  exit 1
fi
echo "::warning::$told"
