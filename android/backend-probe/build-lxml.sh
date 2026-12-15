#!/usr/bin/env bash
# Experimental Linux cross-build. Device and charset compatibility tests are required.
set -euo pipefail
: "${TRACKER_ANDROID_NDK:?Set TRACKER_ANDROID_NDK to an Android NDK directory}"
: "${TRACKER_ANDROID_PYTHON_PREFIX:?Set TRACKER_ANDROID_PYTHON_PREFIX to Android Python headers and libraries}"
: "${TRACKER_HOST_PYTHON:?Set TRACKER_HOST_PYTHON to Python 3.12 with setuptools and wheel}"
: "${TRACKER_LXML_SOURCE:?Set TRACKER_LXML_SOURCE to verified lxml 6.1.3 source}"
: "${TRACKER_LIBXML_SOURCE:?Set TRACKER_LIBXML_SOURCE to verified libxml2 source}"
: "${TRACKER_LIBXSLT_SOURCE:?Set TRACKER_LIBXSLT_SOURCE to verified libxslt source}"
: "${TRACKER_BUILD_DIR:?Set TRACKER_BUILD_DIR to a separate absolute writable build directory}"
scripts=$(cd "$(dirname "$0")" && pwd)
toolchain="$TRACKER_ANDROID_NDK/toolchains/llvm/prebuilt/linux-x86_64"
prefix="$TRACKER_BUILD_DIR/xml"
mkdir -p "$TRACKER_BUILD_DIR/libxml-build" "$TRACKER_BUILD_DIR/libxslt-build" "$TRACKER_BUILD_DIR/wheels"
export CC="$toolchain/bin/aarch64-linux-android26-clang"
export AR="$toolchain/bin/llvm-ar"
export RANLIB="$toolchain/bin/llvm-ranlib"
cd "$TRACKER_BUILD_DIR/libxml-build"
# Android does not expose iconv on every supported version. This restriction is
# experimental and must be addressed before claiming complete parser support.
"$TRACKER_LIBXML_SOURCE/configure" --host=aarch64-linux-android --disable-shared --enable-static --with-pic --without-python --without-lzma --without-iconv --with-zlib --prefix="$prefix"
make -j4
make install
cat > "$prefix/lib/pkgconfig/zlib.pc" <<'EOF'
Name: zlib
Description: Android NDK system zlib
Version: 1.2.11
Libs: -lz
Cflags:
EOF
cd "$TRACKER_BUILD_DIR/libxslt-build"
PKG_CONFIG_PATH="$prefix/lib/pkgconfig" PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig" \
  "$TRACKER_LIBXSLT_SOURCE/configure" --host=aarch64-linux-android --disable-shared --enable-static --with-pic --without-python --without-crypto --with-libxml-prefix="$prefix" --prefix="$prefix"
make -j4
make install
export TRACKER_CFFI_CLANG="$CC" TRACKER_CFFI_LIB=unused
export LDSHARED="bash $scripts/cffi-linker.sh"
export CFLAGS="-I$TRACKER_ANDROID_PYTHON_PREFIX/include/python3.12 -fPIC"
export LDFLAGS="-Wl,-m,aarch64linux -Wl,-z,max-page-size=16384 -L$TRACKER_ANDROID_PYTHON_PREFIX/lib/python3.12 -lpython3.12"
export _PYTHON_HOST_PLATFORM=android_26_arm64_v8a
unset STATICBUILD
export LXML_STATIC_INCLUDE_DIRS="$prefix/include/libxml2:$prefix/include"
export LXML_STATIC_LIBRARY_DIRS="$prefix/lib"
export LXML_STATIC_BINARIES="$prefix/lib/libexslt.a:$prefix/lib/libxslt.a:$prefix/lib/libxml2.a"
export LXML_STATIC_CFLAGS='-fPIC'
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig"
export PKG_CONFIG_LIBDIR="$PKG_CONFIG_PATH"
cd "$TRACKER_LXML_SOURCE"
"$TRACKER_HOST_PYTHON" "$scripts/prepare-cffi-wheel.py" --static build_ext --force bdist_wheel \
  --plat-name android_26_arm64_v8a --dist-dir "$TRACKER_BUILD_DIR/wheels"
