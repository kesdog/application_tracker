#!/usr/bin/env bash
# Experimental Linux cross-build. Device testing is required before use.
set -euo pipefail
: "${TRACKER_ANDROID_NDK:?Set TRACKER_ANDROID_NDK to an Android NDK directory}"
: "${TRACKER_ANDROID_PYTHON_PREFIX:?Set TRACKER_ANDROID_PYTHON_PREFIX to Android Python headers and libraries}"
: "${TRACKER_HOST_PYTHON:?Set TRACKER_HOST_PYTHON to Python 3.12 with setuptools and wheel}"
: "${TRACKER_CFFI_SOURCE:?Set TRACKER_CFFI_SOURCE to verified CFFI 2.1.1 source}"
: "${TRACKER_LIBFFI_SOURCE:?Set TRACKER_LIBFFI_SOURCE to verified libffi source}"
: "${TRACKER_BUILD_DIR:?Set TRACKER_BUILD_DIR to a separate absolute writable build directory}"

scripts=$(cd "$(dirname "$0")" && pwd)
toolchain="$TRACKER_ANDROID_NDK/toolchains/llvm/prebuilt/linux-x86_64"
mkdir -p "$TRACKER_BUILD_DIR/libffi-build" "$TRACKER_BUILD_DIR/wheels"
cd "$TRACKER_BUILD_DIR/libffi-build"
CC="$toolchain/bin/aarch64-linux-android26-clang" AR="$toolchain/bin/llvm-ar" RANLIB="$toolchain/bin/llvm-ranlib" \
  "$TRACKER_LIBFFI_SOURCE/configure" --host=aarch64-linux-android --disable-shared --enable-static --with-pic --prefix="$TRACKER_BUILD_DIR/libffi"
make -j4
make install

export CC="$toolchain/bin/aarch64-linux-android26-clang"
export TRACKER_CFFI_CLANG="$CC"
export TRACKER_CFFI_LIB="$TRACKER_BUILD_DIR/libffi/lib/libffi.a"
export LDSHARED="bash $scripts/cffi-linker.sh"
export CFLAGS="-I$TRACKER_ANDROID_PYTHON_PREFIX/include/python3.12 -fPIC"
export LDFLAGS="-Wl,-m,aarch64linux -Wl,-z,max-page-size=16384 -L$TRACKER_ANDROID_PYTHON_PREFIX/lib/python3.12 -lpython3.12"
export PKG_CONFIG_PATH="$TRACKER_BUILD_DIR/libffi/lib/pkgconfig"
export PKG_CONFIG_LIBDIR="$PKG_CONFIG_PATH"
export _PYTHON_HOST_PLATFORM=android_26_arm64_v8a
cd "$TRACKER_CFFI_SOURCE"
"$TRACKER_HOST_PYTHON" "$scripts/prepare-cffi-wheel.py" build_ext --force bdist_wheel \
  --plat-name android_26_arm64_v8a --dist-dir "$TRACKER_BUILD_DIR/wheels"
