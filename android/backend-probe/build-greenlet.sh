#!/usr/bin/env bash
# Experimental Linux cross-build. Device testing is required before use.
set -euo pipefail
: "${TRACKER_ANDROID_NDK:?Set TRACKER_ANDROID_NDK to an Android NDK directory}"
: "${TRACKER_ANDROID_PYTHON_PREFIX:?Set TRACKER_ANDROID_PYTHON_PREFIX to Android Python headers and libraries}"
: "${TRACKER_HOST_PYTHON:?Set TRACKER_HOST_PYTHON to Python 3.12 with setuptools and wheel}"
: "${TRACKER_GREENLET_SOURCE:?Set TRACKER_GREENLET_SOURCE to verified greenlet 3.5.6 source}"
: "${TRACKER_BUILD_DIR:?Set TRACKER_BUILD_DIR to a separate absolute writable build directory}"
scripts=$(cd "$(dirname "$0")" && pwd)
toolchain="$TRACKER_ANDROID_NDK/toolchains/llvm/prebuilt/linux-x86_64"
mkdir -p "$TRACKER_BUILD_DIR/wheels"
export CC="$toolchain/bin/aarch64-linux-android26-clang"
export TRACKER_CFFI_CLANG="$toolchain/bin/aarch64-linux-android26-clang++"
export TRACKER_CFFI_LIB=unused
export TRACKER_CFFI_LINKER="$scripts/cffi-linker.sh"
export CXX="bash $scripts/greenlet-cxx.sh"
export LDSHARED="bash $scripts/cffi-linker.sh"
export LDCXXSHARED="$LDSHARED"
export CFLAGS="-I$TRACKER_ANDROID_PYTHON_PREFIX/include/python3.12 -fPIC"
export CXXFLAGS="$CFLAGS"
export LDFLAGS="-Wl,-m,aarch64linux -Wl,-z,max-page-size=16384 -static-libstdc++ -L$TRACKER_ANDROID_PYTHON_PREFIX/lib/python3.12 -lpython3.12"
export _PYTHON_HOST_PLATFORM=android_26_arm64_v8a
cd "$TRACKER_GREENLET_SOURCE"
"$TRACKER_HOST_PYTHON" "$scripts/prepare-cffi-wheel.py" build_ext --force bdist_wheel \
  --plat-name android_26_arm64_v8a --dist-dir "$TRACKER_BUILD_DIR/wheels"
