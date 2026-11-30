#!/usr/bin/env python3
"""Build the per-video manifest for train first-week videos. Run once on pastoral.

Writes Code/Model/Week Manifest/first_week_video_manifest.csv — one row per train window
video with the PATHS to its raw files, not the feature values:
  attempt_id, creator_id, youtube_id, relative_day,
  openface_path, openpose_csv_path, openpose_status_path,
  metadata_path, subtitle_path, subtitle_variant,
  has_openface, has_openpose, has_metadata, has_subtitle

This is fast: it only resolves file paths, it never opens the large
OpenFace / OpenPose files. The Dataset (data_loader.py) reads
this manifest and loads the raw files when a video's features are needed,
so the sampling rate or the feature processing can change without
rebuilding a stored cache. Sealed creators are never touched: only
train tables are read.
"""
import csv
import os

BASE = "/home/ganand/Documents/Youtube-Persistence/Code"
DATA = "/mnt/storage/data/75hard"
CHROOT = os.path.join(DATA, "Youtube Data Collection", "channel_downloads")
SPLIT_DIR = os.path.join(BASE, "Model", "Dataset Split")
ATTEMPT_DIR = os.path.join(BASE, "Model", "Attempt Manifest")
OUT_CSV = os.path.join(BASE, "Model", "Week Manifest", "first_week_video_manifest.csv")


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


def main():
    with open(os.path.join(SPLIT_DIR, "train",
                           "train_challenge_attempts.csv"), newline="") as f:
        train_attempts = {r["attempt_id"] for r in csv.DictReader(f)}
    with open(os.path.join(ATTEMPT_DIR, "combined_video_attempt_assignments.csv"), newline="") as f:
        assign = list(csv.DictReader(f))
    rows = []
    for r in assign:
        if not (truthy(r.get("in_observation_window"))
                and r.get("attempt_id") in train_attempts):
            continue
        creator, vid = r.get("creator_id"), r.get("youtube_id")
        cdir = os.path.join(CHROOT, creator)
        info = find_file(os.path.join(cdir, "metadata"), vid, (".info.json",))
        sub = find_file(os.path.join(cdir, "subtitles"), vid, (".en-orig.srt",))
        variant = "en-orig"
        if sub is None:
            sub = find_file(os.path.join(cdir, "subtitles"), vid, (".srt",))
            variant = "en"
        of = find_file(os.path.join(cdir, "features", "openface"), vid, (".csv",),
                       recursive=True)
        op_csv = find_file(os.path.join(cdir, "features", "openpose", "csv"),
                           vid, (".csv",))
        op_status = find_file(os.path.join(cdir, "features", "openpose", "status"),
                              vid, (".json",))
        rows.append({
            "attempt_id": r.get("attempt_id"),
            "creator_id": creator,
            "youtube_id": vid,
            "relative_day": r.get("relative_day"),
            "openface_path": of or "",
            "openpose_csv_path": op_csv or "",
            "openpose_status_path": op_status or "",
            "metadata_path": info or "",
            "subtitle_path": sub or "",
            "subtitle_variant": variant if sub else "",
            "has_openface": 1 if of else 0,
            "has_openpose": 1 if op_csv else 0,
            "has_metadata": 1 if info else 0,
            "has_subtitle": 1 if sub else 0,
        })
    fields = list(rows[0].keys()) if rows else []
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {OUT_CSV}: {len(rows)} video rows")
    print(f"videos missing openface: {sum(1 for r in rows if not r['has_openface'])}")
    print(f"videos missing openpose: {sum(1 for r in rows if not r['has_openpose'])}")
    print(f"videos missing metadata: {sum(1 for r in rows if not r['has_metadata'])}")
    print(f"videos missing subtitle: {sum(1 for r in rows if not r['has_subtitle'])}")
    print("DONE")


if __name__ == "__main__":
    main()
