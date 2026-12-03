#!/bin/sh
# Compare installed host packages with host-packages.lock.
# Usage: check-host.sh [package ...]   (no arguments: check every package in the lock)
# Exit 0 when everything matches. Exit 1 on any mismatch, unless SQ0_ALLOW_HOST_DRIFT=1,
# in which case mismatches are printed as warnings and the exit status is 0.
# To install the pinned set:
#   apt-get install -y $(awk '!/^#/ && NF {printf "%s=%s ", $1, $2}' host-packages.lock)
LOCK="$(dirname "$0")/host-packages.lock"
bad=0
want() { [ $# -eq 0 ] && return 0; for w in $WANT; do [ "$w" = "$1" ] && return 0; done; return 1; }
WANT="$*"
while read -r pkg ver file sum; do
  case "$pkg" in ''|\#*) continue ;; esac
  [ -n "$WANT" ] && ! want "$pkg" && continue
  have=$(dpkg-query -W -f='${Version}' "$pkg" 2>/dev/null)
  if [ "$have" != "$ver" ]; then
    echo "host drift: $pkg is '${have:-not installed}', lock says '$ver'"; bad=1
  fi
  if [ -n "$file" ]; then
    if ! echo "$sum  $file" | sha256sum -c --quiet >/dev/null 2>&1; then
      echo "host drift: $file does not match the locked sha256"; bad=1
    fi
  fi
done < "$LOCK"
if [ "$bad" -ne 0 ]; then
  if [ "${SQ0_ALLOW_HOST_DRIFT:-0}" = 1 ]; then
    echo "WARNING: host packages differ from $LOCK (SQ0_ALLOW_HOST_DRIFT=1). Say so in any result."
    exit 0
  fi
  echo "ERROR: host packages differ from $LOCK. Install the pinned set, or set SQ0_ALLOW_HOST_DRIFT=1 and record the drift."
  exit 1
fi
echo "host packages match $LOCK"
