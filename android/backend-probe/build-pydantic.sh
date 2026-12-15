#!/usr/bin/env bash
# Experimental Linux cross-build. The resulting wheel still needs Android device validation.
set -euo pipefail
: "${TRACKER_ANDROID_NDK:?Set TRACKER_ANDROID_NDK to an Android NDK directory}"
: "${TRACKER_ANDROID_PYTHON_LIB:?Set TRACKER_ANDROID_PYTHON_LIB to the Android libpython3.12.so}"
: "${TRACKER_RUST_BIN:?Set TRACKER_RUST_BIN to a Rust toolchain bin directory}"
: "${TRACKER_HOST_PYTHON:?Set TRACKER_HOST_PYTHON to a Python 3.12 executable with maturin}"
: "${TRACKER_PYDANTIC_SOURCE:?Set TRACKER_PYDANTIC_SOURCE to verified pydantic-core 2.50.1 source}"
: "${TRACKER_BUILD_DIR:?Set TRACKER_BUILD_DIR to a separate writable build directory}"

mkdir -p "$TRACKER_BUILD_DIR/python-lib" "$TRACKER_BUILD_DIR/wheels"
cp "$TRACKER_ANDROID_PYTHON_LIB" "$TRACKER_BUILD_DIR/python-lib/libpython3.12.so"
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
export PATH="$TRACKER_RUST_BIN:$PATH"
export RUSTC="$TRACKER_RUST_BIN/rustc"
export CARGO_HOME="$TRACKER_BUILD_DIR/cargo"
export CARGO_TARGET_DIR="$TRACKER_BUILD_DIR/target"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$toolchain/bin/aarch64-linux-android26-clang"
export CC_aarch64_linux_android="$toolchain/bin/aarch64-linux-android26-clang"
export AR_aarch64_linux_android="$toolchain/bin/llvm-ar"
# Android devices may use 16 KiB memory pages; every ELF LOAD segment must align.
export RUSTFLAGS="${RUSTFLAGS:-} -C link-arg=-Wl,-z,max-page-size=16384"
export PYO3_CONFIG_FILE="$TRACKER_BUILD_DIR/pyo3-config.txt"
export PYO3_PYTHON="$TRACKER_HOST_PYTHON"
cd "$TRACKER_PYDANTIC_SOURCE"
"$TRACKER_HOST_PYTHON" -m maturin build --locked --release --target aarch64-linux-android \
  --interpreter "$TRACKER_HOST_PYTHON" --out "$TRACKER_BUILD_DIR/wheels"
