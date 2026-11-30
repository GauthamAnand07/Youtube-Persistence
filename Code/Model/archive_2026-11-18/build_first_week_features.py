#!/usr/bin/env python3
"""Build per-video first-week features for train_only attempts. Run once on pastoral.

Run on pastoral (tmux recommended — it reads 429 large OpenFace CSVs):
  cd ~/Documents/Youtube-Persistence
  tmux new -s featbuild
  python3 Code/Model/build_first_week_features.py
  (Ctrl-b d to detach; tmux attach -t featbuild to check progress)

What it does:
  - Takes the in_observation_window videos for train_only attempts
    (429 videos, 89 attempts) from video_attempt_assignments.csv.
  - For each video computes one feature row:
      duration_sec     from metadata/<id>.info.json ("duration")
      word_count       from subtitles/<id>.en-orig.srt (fallback .en.srt)
      OpenFace         means/stds of gaze angles, head pose, AU intensities
                       (_r), AU presence rates (_c), confidence, success
                       from features/openface/<id>.csv (every 10th frame)
      OpenPose         mean keypoint confidence + detection stats from
                       features/openpose/csv/<id>.csv and status/<id>.json
  - Writes Code/Model/first_week_video_features.csv (one row per video).
  - Resumable/idempotent: re-running skips videos already in the cache.

Sealed creators are never touched: only train_only tables are read.
"""
import csv
import glob
import json
import os
import re
import sys
from multiprocessing import Pool

import pandas as pd

BASE = "/home/ganand/Documents/Youtube-Persistence/Code"
DATA = "/mnt/storage/data/75hard"
CHROOT = os.path.join(DATA, "Youtube Data Collection", "channel_downloads")
ATTEMPT_DIR = os.path.join(BASE, "Data Analysis", "Attempt Dataset")
OUT_CSV = os.path.join(BASE, "Model", "first_week_video_features.csv")

FRAME_STRIDE = 10   # sample every 10th OpenFace frame (means/stds only)
N_WORKERS = 6

AU_NUMS = [1, 2, 4, 5, 6, 7, 9, 10, 12, 14, 15, 17, 20, 23, 25, 26, 28, 45]
OF_COLS = (
    ["gaze_angle_x", "gaze_angle_y"]
    + ["pose_Tx", "pose_Ty", "pose_Tz", "pose_Rx", "pose_Ry", "pose_Rz"]
    + [f"AU{n:02d}_r" for n in AU_NUMS]
    + [f"AU{n:02d}_c" for n in AU_NUMS]
    + ["confidence", "success"]
)


def truthy(v):
    return str(v).strip().lower() in ("true", "1", "t", "yes", "y")


def find_file(cdir, vid, exts, recursive=False):
    """First file under cdir whose name contains vid and ends with exts."""
    if not os.path.isdir(cdir):
        return None
    if recursive:
        cands = []
        for root, _, files in os.walk(cdir):
            cands.extend(os.path.join(root, f) for f in files
                         if vid in f and f.endswith(exts))
        return sorted(cands)[0] if cands else None
    cands = [os.path.join(cdir, f) for f in os.listdir(cdir)
             if vid in f and f.endswith(exts)]
    return sorted(cands)[0] if cands else None


def srt_word_count(path):
    words = 0
    with open(path, errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.isdigit() or "-->" in line:
                continue
            line = re.sub(r"<[^>]+>", " ", line)
            words += len(line.split())
    return words


def openface_features(path):
    """Mean/std aggregates for the selected columns; None if unreadable."""
    try:
        header = pd.read_csv(path, nrows=0)
        use = [c for c in OF_COLS if c in header.columns]
        if not use:
            return None, "no selected columns in header"
        df = pd.read_csv(path, usecols=use)
    except Exception as e:
        return None, f"read failed: {type(e).__name__}: {e}"
    if len(df) == 0:
        return None, "0 rows"
    df = df.iloc[::FRAME_STRIDE]
    out = {"of_n_frames": len(df)}
    for c in use:
        s = pd.to_numeric(df[c], errors="coerce")
        if c.endswith("_c") or c in ("success",):
            out[f"of_{c}_mean"] = float(s.mean())
        else:
            out[f"of_{c}_mean"] = float(s.mean())
            out[f"of_{c}_std"] = float(s.std())
    return out, None


def openpose_features(creator, vid):
    """Aggregates from csv/<vid>.csv + status/<vid>.json; (dict, error)."""
    out = {}
    csv_path = find_file(os.path.join(CHROOT, creator, "features", "openpose", "csv"),
                         vid, (".csv",))
    if csv_path is None:
        return None, "no openpose csv"
    try:
        df = pd.read_csv(csv_path)
        conf_cols = [c for c in df.columns if c.endswith("_confidence")]
        out["op_n_rows"] = len(df)
        out["op_n_frames"] = int(df["frame_index"].nunique()) if "frame_index" in df else None
        out["op_mean_conf"] = float(df[conf_cols].values.mean()) if conf_cols else None
    except Exception as e:
        return None, f"csv read failed: {type(e).__name__}: {e}"
    status_path = find_file(os.path.join(CHROOT, creator, "features", "openpose", "status"),
                            vid, (".json",))
    if status_path is not None:
        try:
            with open(status_path) as f:
                st = json.load(f)
            for k in ("detection_rate", "mean_confidence", "sampled_frames",
                      "frames_with_people", "person_rows"):
                out[f"op_status_{k}"] = st.get(k)
            out["op_status_state"] = st.get("state")
        except Exception as e:
            out["op_status_error"] = f"{type(e).__name__}: {e}"
    return out, None


def process_video(job):
    creator, vid, attempt_id, relative_day, video_path = job
    row = {"attempt_id": attempt_id, "creator_id": creator, "youtube_id": vid,
           "relative_day": relative_day}
    cdir = os.path.join(CHROOT, creator)
    # duration from yt-dlp info.json
    info = find_file(os.path.join(cdir, "metadata"), vid, (".info.json",))
    row["has_metadata"] = 1 if info else 0
    row["duration_sec"] = None
    if info:
        try:
            with open(info) as f:
                row["duration_sec"] = json.load(f).get("duration")
        except Exception as e:
            row["metadata_error"] = f"{type(e).__name__}: {e}"
    # transcript word count: prefer .en-orig.srt, fall back to .en.srt
    sub = find_file(os.path.join(cdir, "subtitles"), vid, (".en-orig.srt",))
    used = "en-orig"
    if sub is None:
        sub = find_file(os.path.join(cdir, "subtitles"), vid, (".srt",))
        used = "en"
    row["has_subtitle"] = 1 if sub else 0
    row["subtitle_variant"] = used if sub else None
    row["word_count"] = srt_word_count(sub) if sub else 0
    # OpenFace
    of_path = find_file(os.path.join(cdir, "features", "openface"), vid, (".csv",),
                        recursive=True)
    row["has_openface"] = 1 if of_path else 0
    if of_path:
        feats, err = openface_features(of_path)
        if feats:
            row.update(feats)
        else:
            row["openface_error"] = err
    # OpenPose
    op_feats, op_err = openpose_features(creator, vid)
    row["has_openpose"] = 1 if op_feats else 0
    if op_feats:
        row.update(op_feats)
    elif op_err:
        row["openpose_error"] = op_err
    return row


def main():
    with open(os.path.join(BASE, "Model", "Dataset Split", "train_only",
                           "challenge_attempts.csv"), newline="") as f:
        train_attempts = {r["attempt_id"] for r in csv.DictReader(f)}
    with open(os.path.join(ATTEMPT_DIR, "video_attempt_assignments.csv"), newline="") as f:
        assign = list(csv.DictReader(f))
    jobs = []
    for r in assign:
        if truthy(r.get("in_observation_window")) and r.get("attempt_id") in train_attempts:
            jobs.append((r.get("creator_id"), r.get("youtube_id"), r.get("attempt_id"),
                         r.get("relative_day"), r.get("video_path")))
    print(f"train window videos to process: {len(jobs)}")
    done = set()
    if os.path.exists(OUT_CSV):
        with open(OUT_CSV, newline="") as f:
            done = {r["youtube_id"] for r in csv.DictReader(f)}
        print(f"already in cache: {len(done)} (will skip)")
    todo = [j for j in jobs if j[1] not in done]
    print(f"to process now: {len(todo)}")
    rows = []
    if os.path.exists(OUT_CSV):
        with open(OUT_CSV, newline="") as f:
            rows = list(csv.DictReader(f))
    errors = []
    with Pool(N_WORKERS) as pool:
        for i, row in enumerate(pool.imap_unordered(process_video, todo), 1):
            rows.append(row)
            if any(k.endswith("_error") for k in row):
                errors.append((row["youtube_id"],
                               {k: v for k, v in row.items() if k.endswith("_error")}))
            if i % 25 == 0 or i == len(todo):
                print(f"  processed {i}/{len(todo)}")
    fields = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {OUT_CSV}: {len(rows)} video rows")
    print(f"videos with an error field: {len(errors)}")
    for vid, err in errors[:20]:
        print(f"  {vid}: {err}")
    print("DONE")


if __name__ == "__main__":
    main()
