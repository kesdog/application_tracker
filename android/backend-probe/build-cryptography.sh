#!/usr/bin/env bash
# Experimental Linux cross-build. Device testing is required before use.
set -euo pipefail
: "${TRACKER_ANDROID_NDK:?Set TRACKER_ANDROID_NDK to an Android NDK directory}"
: "${TRACKER_ANDROID_PYTHON_PREFIX:?Set TRACKER_ANDROID_PYTHON_PREFIX to the Android Python headers and lib directory}"
: "${TRACKER_RUST_BIN:?Set TRACKER_RUST_BIN to a Rust toolchain bin directory}"
: "${TRACKER_HOST_PYTHON:?Set TRACKER_HOST_PYTHON to Python 3.12 with maturin, cffi and setuptools}"
: "${TRACKER_CRYPTO_SOURCE:?Set TRACKER_CRYPTO_SOURCE to verified cryptography 50.0.2 source}"
: "${TRACKER_OPENSSL_SOURCE:?Set TRACKER_OPENSSL_SOURCE to a verified OpenSSL source directory}"
: "${TRACKER_BUILD_DIR:?Set TRACKER_BUILD_DIR to a separate absolute writable build directory}"

mkdir -p "$TRACKER_BUILD_DIR/python-lib" "$TRACKER_BUILD_DIR/wheels" "$TRACKER_BUILD_DIR/openssl-src"
cp "$TRACKER_ANDROID_PYTHON_PREFIX/lib/python3.12/libpython3.12.so" "$TRACKER_BUILD_DIR/python-lib/libpython3.12.so"
cat > "$TRACKER_BUILD_DIR/pyo3-config.txt" <<EOF
implementation=CPython
version=3.12
shared=true
abi3=false
lib_name=python3.12
lib_dir=$TRACKER_BUILD_DIR/python-lib
pointer_width=64
build_flags=
suppress_build_script_link_lines=false
EOF

toolchain="$TRACKER_ANDROID_NDK/toolchains/llvm/prebuilt/linux-x86_64"
export ANDROID_NDK_ROOT="$TRACKER_ANDROID_NDK"
export PATH="$TRACKER_RUST_BIN:$toolchain/bin:$PATH"
# Keep generated OpenSSL files outside the verified source tree.
cd "$TRACKER_BUILD_DIR/openssl-src"
"$TRACKER_OPENSSL_SOURCE/Configure" android-arm64 -D__ANDROID_API__=26 no-shared no-tests --prefix="$TRACKER_BUILD_DIR/openssl"
make -j4 build_libs
make install_dev
export RUSTC="$TRACKER_RUST_BIN/rustc"
export CARGO_HOME="$TRACKER_BUILD_DIR/cargo"
export CARGO_TARGET_DIR="$TRACKER_BUILD_DIR/target"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$toolchain/bin/aarch64-linux-android26-clang"
export CC_aarch64_linux_android="$toolchain/bin/aarch64-linux-android26-clang"
export AR_aarch64_linux_android="$toolchain/bin/llvm-ar"
export RUSTFLAGS="${RUSTFLAGS:-} -C link-arg=-Wl,-z,max-page-size=16384"
export PYO3_CONFIG_FILE="$TRACKER_BUILD_DIR/pyo3-config.txt"
export PYO3_PYTHON="$TRACKER_HOST_PYTHON"
export PYO3_CROSS_LIB_DIR="$TRACKER_ANDROID_PYTHON_PREFIX/lib/python3.12"
export AARCH64_LINUX_ANDROID_OPENSSL_DIR="$TRACKER_BUILD_DIR/openssl"
export OPENSSL_STATIC=1
cd "$TRACKER_CRYPTO_SOURCE"
"$TRACKER_HOST_PYTHON" -m maturin build --locked --release --target aarch64-linux-android \
  --interpreter "$TRACKER_HOST_PYTHON" --out "$TRACKER_BUILD_DIR/wheels"
