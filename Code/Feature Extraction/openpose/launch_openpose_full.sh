#!/usr/bin/env bash
set -u
CODE='/home/ganand/Documents/Youtube-Persistence/Code/Feature Extraction/openpose/openpose_batch.py'
LOGDIR='/mnt/storage/data/75hard/openpose_batch/logs'
mkdir -p "$LOGDIR"
export LD_LIBRARY_PATH='/mnt/storage/data/75hard/tools/openpose-system-deps/usr/lib/x86_64-linux-gnu:/mnt/storage/data/75hard/tools/OpenPose/build/caffe/src/openpose_lib-build/install/lib:/mnt/storage/data/75hard/tools/OpenPose/build/caffe/src/openpose_lib-build/lib:/usr/lib/x86_64-linux-gnu'
for i in 0 1 2 3 4 5; do
  (export SHARD_INDEX="$i" SHARD_TOTAL=6 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2; python3 "$CODE" >> "$LOGDIR/shard_$i.log" 2>&1) &
  echo $! > "$LOGDIR/shard_$i.pid"
done
wait
