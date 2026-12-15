#!/usr/bin/env bash
set -euo pipefail
args=()
for arg in "$@"; do
  case "$arg" in
    # The host library directory can otherwise supply an x86 libffi to the ARM linker.
    -L/usr/lib/x86_64-linux-gnu) ;;
    -lrt) ;; # Android exposes realtime functions from libc.
    -lffi) args+=("$TRACKER_CFFI_LIB") ;;
    *) args+=("$arg") ;;
  esac
done
exec "$TRACKER_CFFI_CLANG" -shared "${args[@]}"
