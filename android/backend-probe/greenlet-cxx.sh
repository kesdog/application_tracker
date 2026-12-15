#!/usr/bin/env bash
set -euo pipefail
for arg in "$@"; do
  if [[ "$arg" == '-c' ]]; then exec "$TRACKER_CFFI_CLANG" "$@"; fi
done
exec bash "$TRACKER_CFFI_LINKER" "$@"
