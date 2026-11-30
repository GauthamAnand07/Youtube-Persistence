#!/usr/bin/env bash
set -Eeuo pipefail

SRC="/mnt/storage/data/75hard/tools/OpenPose"
BUILD="$SRC/build"
DEPS="/mnt/storage/data/75hard/tools/openpose-system-deps"
DEBS="/tmp/openpose-system-debs"
LOG="/mnt/storage/data/75hard/openpose_rebuild_cpu.log"
MODEL="$SRC/models/pose/body_25/pose_iter_584000.caffemodel"
TEST_OUT="/mnt/storage/data/75hard/openpose_smoke_test"

export PATH="/usr/bin:/bin"
unset CONDA_PREFIX CONDA_DEFAULT_ENV PYTHONPATH
unset CMAKE_PREFIX_PATH PKG_CONFIG_PATH LD_LIBRARY_PATH LIBRARY_PATH CPATH

echo "STEP 1: Validate paths"
test -d "$SRC/.git"
test -s "$MODEL"

echo "STEP 2: Stop previous sessions"
tmux kill-session -t openpose-build 2>/dev/null || true

echo "STEP 3: Remove failed build and local dependencies"
rm -rf "$BUILD"
rm -rf "$DEPS"
rm -rf "$DEBS"
rm -rf "$TEST_OUT"

mkdir -p "$BUILD" "$DEPS" "$DEBS" "$TEST_OUT"

echo "STEP 4: Restore original OpenPose and Caffe sources"
git -C "$SRC" reset --hard HEAD
git -C "$SRC" submodule update --init --recursive
git -C "$SRC/3rdparty/caffe" reset --hard 1807aada
git -C "$SRC/3rdparty/caffe" clean -fdx

echo "STEP 5: Download matching Ubuntu development packages without sudo"
cd "$DEBS"

/usr/bin/apt-get download \
    protobuf-compiler \
    libprotobuf-dev \
    libprotobuf32t64 \
    libprotoc32t64 \
    libgoogle-glog-dev \
    libgflags-dev \
    libgflags2.2 \
    libgoogle-glog0v6t64 \
    libhdf5-dev \
    libhdf5-103-1t64 \
    libhdf5-cpp-103-1t64 \
    libhdf5-fortran-102t64 \
    libhdf5-hl-100t64 \
    libopenblas-dev \
    libopenblas-pthread-dev \
    libopenblas0-pthread

for package in ./*.deb; do
    /usr/bin/dpkg-deb -x "$package" "$DEPS"
done

test -x "$DEPS/usr/bin/protoc"
LD_LIBRARY_PATH="$DEPS/usr/lib/x86_64-linux-gnu:/usr/lib/x86_64-linux-gnu" "$DEPS/usr/bin/protoc" --version

echo "STEP 6: Patch legacy Caffe for the current compiler and OpenCV"

/usr/bin/sed -i \
    's/set(BLAS "Atlas"/set(BLAS "Open"/' \
    "$SRC/3rdparty/caffe/cmake/Dependencies.cmake"

# OpenPose only requires the Caffe library, not Caffe tools, tests or examples.
/usr/bin/sed -i -E \
    's@^([[:space:]]*)add_subdirectory\((tools|examples|python|matlab|docs)\)@\1# disabled for OpenPose-only build: add_subdirectory(\2)@' \
    "$SRC/3rdparty/caffe/CMakeLists.txt"

/usr/bin/sed -i -E \
    's|^([[:space:]]*)add_subdirectory\(test\)|\1# disabled for OpenPose-only build: add_subdirectory(test)|' \
    "$SRC/3rdparty/caffe/src/caffe/CMakeLists.txt"

find "$SRC/3rdparty/caffe" -type f \( -name '*.cpp' -o -name '*.hpp' \) -print0 |
    xargs -0 /usr/bin/sed -i \
        -e 's/CV_LOAD_IMAGE_COLOR/cv::IMREAD_COLOR/g' \
        -e 's/CV_LOAD_IMAGE_GRAYSCALE/cv::IMREAD_GRAYSCALE/g' \
        -e 's/CV_LOAD_IMAGE_UNCHANGED/cv::IMREAD_UNCHANGED/g'

find "$SRC/3rdparty/caffe" -type f \( -name '*.cpp' -o -name '*.hpp' \) -print0 |
    xargs -0 /usr/bin/sed -i -E \
        's/SetTotalBytesLimit\(([^,]+),[[:space:]]*[^)]+\)/SetTotalBytesLimit(\1)/g'

echo "STEP 7: Configure CPU-only OpenPose"

export CC="/usr/bin/gcc-12"
export CXX="/usr/bin/g++-12"
export CMAKE_POLICY_VERSION_MINIMUM="3.5"
export PATH="$DEPS/usr/bin:/usr/bin:/bin"
export CMAKE_PREFIX_PATH="$DEPS/usr"
export CMAKE_INCLUDE_PATH="$DEPS/usr/include:$DEPS/usr/include/x86_64-linux-gnu:$DEPS/usr/include/x86_64-linux-gnu/openblas-pthread"
export CMAKE_LIBRARY_PATH="$DEPS/usr/lib/x86_64-linux-gnu"
export PKG_CONFIG_PATH="$DEPS/usr/lib/x86_64-linux-gnu/pkgconfig"
export CPATH="$DEPS/usr/include:$DEPS/usr/include/x86_64-linux-gnu:$DEPS/usr/include/x86_64-linux-gnu/openblas-pthread"
export LIBRARY_PATH="$DEPS/usr/lib/x86_64-linux-gnu"
export LD_LIBRARY_PATH="$DEPS/usr/lib/x86_64-linux-gnu:/usr/lib/x86_64-linux-gnu"

/usr/bin/cmake -S "$SRC" -B "$BUILD" \
    -DGPU_MODE:STRING=CPU_ONLY \
    -DUSE_CUDNN=OFF \
    -DUSE_MKL=OFF \
    -DBUILD_CAFFE=ON \
    -DBUILD_EXAMPLES=ON \
    -DBUILD_PYTHON=OFF \
    -DDOWNLOAD_BODY_25_MODEL=OFF \
    -DDOWNLOAD_FACE_MODEL=OFF \
    -DDOWNLOAD_HAND_MODEL=OFF \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=/usr/bin/gcc-12 \
    -DCMAKE_CXX_COMPILER=/usr/bin/g++-12 \
    -DCMAKE_PREFIX_PATH="$DEPS/usr"

echo "STEP 8: Build Caffe"
CMAKE_PREFIX_PATH="$DEPS/usr" \
CMAKE_INCLUDE_PATH="$CMAKE_INCLUDE_PATH" \
CMAKE_LIBRARY_PATH="$CMAKE_LIBRARY_PATH" \
PKG_CONFIG_PATH="$PKG_CONFIG_PATH" \
CPATH="$CPATH" \
LIBRARY_PATH="$LIBRARY_PATH" \
LD_LIBRARY_PATH="$LD_LIBRARY_PATH" \
/usr/bin/cmake --build "$BUILD" --target openpose_lib --parallel 24

CAFFE_INSTALL="$BUILD/caffe/src/openpose_lib-build/install"
test -s "$CAFFE_INSTALL/lib/libcaffe.so"

echo "STEP 9: Reconfigure OpenPose against the completed Caffe library"

/usr/bin/cmake -S "$SRC" -B "$BUILD" \
    -DGPU_MODE:STRING=CPU_ONLY \
    -DUSE_CUDNN=OFF \
    -DBUILD_CAFFE=OFF \
    -DBUILD_EXAMPLES=ON \
    -DBUILD_PYTHON=OFF \
    -DDOWNLOAD_BODY_25_MODEL=OFF \
    -DDOWNLOAD_FACE_MODEL=OFF \
    -DDOWNLOAD_HAND_MODEL=OFF \
    -DCMAKE_BUILD_TYPE=Release \
    -DCaffe_INCLUDE_DIRS="$CAFFE_INSTALL/include" \
    -DCaffe_LIBS="$CAFFE_INSTALL/lib/libcaffe.so" \
    -DCMAKE_C_COMPILER=/usr/bin/gcc-12 \
    -DCMAKE_CXX_COMPILER=/usr/bin/g++-12 \
    -DCMAKE_PREFIX_PATH="$DEPS/usr"

echo "STEP 10: Build OpenPose executable"
/usr/bin/cmake --build "$BUILD" --target openpose.bin --parallel 24

BINARY="$BUILD/examples/openpose/openpose.bin"
test -x "$BINARY"

echo "STEP 11: Test executable"
"$BINARY" --help >/tmp/openpose_help.txt 2>&1
head -n 5 /tmp/openpose_help.txt

echo "STEP 12: Test five frames from a real dataset video"
VIDEO="$(find "/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads" \
    -type f -path '*/videos/*.mp4' -print -quit)"

test -n "$VIDEO"
echo "TEST_VIDEO=$VIDEO"

"$BINARY" \
    --video "$VIDEO" \
    --model_folder "$SRC/models/" \
    --frame_last 4 \
    --display 0 \
    --render_pose 0 \
    --write_json "$TEST_OUT"

JSON_COUNT="$(find "$TEST_OUT" -type f -name '*.json' | wc -l)"
echo "SMOKE_TEST_JSON_FILES=$JSON_COUNT"

test "$JSON_COUNT" -gt 0

echo "OPENPOSE_CPU_READY"
echo "BINARY=$BINARY"
echo "MODEL=$MODEL"
echo "TEST_OUTPUT=$TEST_OUT"
