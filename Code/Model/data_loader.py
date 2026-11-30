#!/usr/bin/env python3
"""First-week Dataset + DataLoader v2: lazy loading from raw files.

Replaces the v1 stored cache (first_week_video_features.csv) with a
manifest of file paths (first_week_video_manifest.csv). The Dataset loads
the OpenFace / OpenPose / metadata / subtitle files when an example's
features are needed and keeps the result in memory — so the sampling rate
(FRAME_STRIDE) or the feature processing can change without rebuilding a
stored cache, and there is only one copy of the data: the raw files.

Run on pastoral (after build_first_week_manifest.py has produced the manifest):
  python3 Code/Model/data_loader.py

Defaults (v2, change the constants below to change them):
  TARGET: binary — 1 if outcome_label == 'completed_or_day_75' else 0.
  REPRESENTATION: pooled — each attempt's feature vector is the mean of its
    window videos' per-video features, plus n_window_videos and days_covered.
  SPLIT: creator-grouped train/val inside train (seed 42, val 20%).
  LOADING: the manifest stores paths, not values. get_dataloaders()
    preloads all attempts by default (one pass over the raw files, a few
    minutes, like the v1 build); pass preload=False to load each attempt's
    files the first time that example is requested instead. Either way
    nothing is written to disk — the next run re-derives everything from
    the raw files with the current parameters. To change the sampling rate,
    pass frame_stride=... (or edit FRAME_STRIDE below); no cache rebuild.

Each example carries: features (tensor), label (0/1), outcome_label (str),
attempt_id, creator_id. Sealed creators never appear: only train tables
and the train-only manifest are read, and the smoke test asserts that no
sealed attempt_id is present and that train/val creator sets are disjoint.

To use from training code:
  from data_loader import get_dataloaders
  train_loader, val_loader = get_dataloaders(batch_size=16)
"""
import csv
import json
import os
import re
from multiprocessing import Pool

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, Dataset

BASE = "/home/ganand/Documents/Youtube-Persistence/Code"
MANIFEST = os.path.join(BASE, "Model", "Week Manifest", "first_week_video_manifest.csv")
TRAIN_ATTEMPTS = os.path.join(BASE, "Model", "Dataset Split", "train",
                              "train_challenge_attempts.csv")
SEALED_ATTEMPTS = os.path.join(BASE, "Model", "Dataset Split", "test",
                               "test_challenge_attempts.csv")

COMPLETED_LABEL = "completed_or_day_75"  
VAL_FRACTION = 0.2
SEED = 42
FRAME_STRIDE = 10   
N_WORKERS = 6      

AU_NUMS = [1, 2, 4, 5, 6, 7, 9, 10, 12, 14, 15, 17, 20, 23, 25, 26, 28, 45]
OF_COLS = (
    ["gaze_angle_x", "gaze_angle_y"]
    + ["pose_Tx", "pose_Ty", "pose_Tz", "pose_Rx", "pose_Ry", "pose_Rz"]
    + [f"AU{n:02d}_r" for n in AU_NUMS]
    + [f"AU{n:02d}_c" for n in AU_NUMS]
    + ["confidence", "success"]
)

ID_COLS = {"attempt_id", "creator_id", "youtube_id", "subtitle_variant",
           "openface_error", "openpose_error", "metadata_error",
           "op_status_state", "op_status_error"}


def canonical_feature_cols():
    """Fixed feature order, mirroring the v1 cache columns: per-video
    aggregates (mean/std) plus the four pooled count columns. v1 reported
    91 features; this list has 93 — the smoke test names any columns that
    are all-zero here, i.e. features the raw files do not actually carry."""
    cols = ["relative_day", "has_metadata", "duration_sec", "has_subtitle",
            "word_count", "has_openface", "of_n_frames"]
    for c in OF_COLS:
        cols.append(f"of_{c}_mean")
        if not (c.endswith("_c") or c == "success"):
            cols.append(f"of_{c}_std")
    cols += ["has_openpose", "op_n_rows", "op_n_frames", "op_mean_conf",
             "op_status_detection_rate", "op_status_mean_confidence",
             "op_status_sampled_frames", "op_status_frames_with_people",
             "op_status_person_rows",
             "n_window_videos", "days_covered", "total_words", "mean_duration_sec"]
    return cols


def label_for(outcome_label):
    return 1 if outcome_label == COMPLETED_LABEL else 0


def _to_int(v):
    """'1' or '1.0' -> 1; None/'' -> None. (relative_day arrives from the
    assignments CSV as a float string like '1.0', which int() rejects.)"""
    if v in (None, ""):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return int(float(v))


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


def openface_features(path, frame_stride=FRAME_STRIDE):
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
    df = df.iloc[::frame_stride]
    out = {"of_n_frames": len(df)}
    for c in use:
        s = pd.to_numeric(df[c], errors="coerce")
        out[f"of_{c}_mean"] = float(s.mean())
        if not (c.endswith("_c") or c == "success"):
            out[f"of_{c}_std"] = float(s.std())
    return out, None


def openpose_features(csv_path, status_path):
    """Aggregates from the OpenPose csv + status json; (dict, error)."""
    out = {}
    if not csv_path:
        return None, "no openpose csv"
    try:
        df = pd.read_csv(csv_path)
        conf_cols = [c for c in df.columns if c.endswith("_confidence")]
        out["op_n_rows"] = len(df)
        out["op_n_frames"] = int(df["frame_index"].nunique()) if "frame_index" in df else None
        out["op_mean_conf"] = float(df[conf_cols].values.mean()) if conf_cols else None
    except Exception as e:
        return None, f"csv read failed: {type(e).__name__}: {e}"
    if status_path:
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


def video_row(m, frame_stride=FRAME_STRIDE):
    """Load one manifest row's raw files and return its per-video feature
    dict. Same keys as a v1 cache row, so pooling is identical."""
    row = {"attempt_id": m["attempt_id"], "creator_id": m["creator_id"],
           "youtube_id": m["youtube_id"],
           "relative_day": _to_int(m.get("relative_day"))}
    info = m.get("metadata_path") or ""
    row["has_metadata"] = 1 if info else 0
    row["duration_sec"] = None
    if info:
        try:
            with open(info) as f:
                row["duration_sec"] = json.load(f).get("duration")
        except Exception as e:
            row["metadata_error"] = f"{type(e).__name__}: {e}"
    # transcript word count
    sub = m.get("subtitle_path") or ""
    row["has_subtitle"] = 1 if sub else 0
    row["subtitle_variant"] = m.get("subtitle_variant") or None
    row["word_count"] = srt_word_count(sub) if sub else 0
    # OpenFace
    of_path = m.get("openface_path") or ""
    row["has_openface"] = 1 if of_path else 0
    if of_path:
        feats, err = openface_features(of_path, frame_stride)
        if feats:
            row.update(feats)
        else:
            row["openface_error"] = err
    # OpenPose
    op_feats, op_err = openpose_features(m.get("openpose_csv_path") or "",
                                         m.get("openpose_status_path") or "")
    row["has_openpose"] = 1 if op_feats else 0
    if op_feats:
        row.update(op_feats)
    elif op_err:
        row["openpose_error"] = op_err
    return row


def _load_one(job):
    m, stride = job
    return video_row(m, stride)


def _load_all_video_rows(manifest, frame_stride, n_workers):
    rows = []
    if n_workers and n_workers > 1:
        with Pool(n_workers) as pool:
            for i, row in enumerate(pool.imap_unordered(
                    _load_one, [(m, frame_stride) for m in manifest]), 1):
                rows.append(row)
                if i % 25 == 0 or i == len(manifest):
                    print(f"  loaded {i}/{len(manifest)}")
    else:
        for i, m in enumerate(manifest, 1):
            rows.append(video_row(m, frame_stride))
            if i % 25 == 0 or i == len(manifest):
                print(f"  loaded {i}/{len(manifest)}")
    return pd.DataFrame(rows)


def _pool_video_frame(vid):
    """Pool per-video rows into one row per attempt (same as v1), reindexed
    to the canonical feature list so every attempt has the same columns."""
    numeric = [c for c in vid.columns
               if c not in ID_COLS and pd.api.types.is_numeric_dtype(vid[c])]
    extra = [c for c in numeric if c not in set(canonical_feature_cols())]
    if extra:
        print(f"  WARNING: data has feature columns outside the canonical list: {extra}")
    grouped = vid.groupby("attempt_id")[numeric].mean()
    grouped["n_window_videos"] = vid.groupby("attempt_id").size()
    grouped["days_covered"] = vid.groupby("attempt_id")["relative_day"].nunique()
    grouped["total_words"] = vid.groupby("attempt_id")["word_count"].sum()
    grouped["mean_duration_sec"] = vid.groupby("attempt_id")["duration_sec"].mean()
    return grouped.reset_index().reindex(
        columns=["attempt_id"] + canonical_feature_cols())


def build_attempt_table(manifest_csv=MANIFEST, frame_stride=FRAME_STRIDE,
                        n_workers=N_WORKERS):
    """Load every manifest video's raw files and pool into one row per
    attempt. Returns (table, feature_cols) — same shape as v1's
    build_attempt_table, except the features come from the raw files at
    load time instead of from a stored cache."""
    if not os.path.exists(manifest_csv):
        raise FileNotFoundError(
            f"manifest not found: {manifest_csv}\n"
            "Run build_first_week_manifest.py first.")
    with open(manifest_csv, newline="") as f:
        manifest = list(csv.DictReader(f))
    print(f"train window videos to load: {len(manifest)}")
    vid = _load_all_video_rows(manifest, frame_stride, n_workers)
    table = _pool_video_frame(vid)
    with open(TRAIN_ATTEMPTS, newline="") as f:
        attempts = pd.DataFrame(list(csv.DictReader(f)))
    table = table.merge(attempts[["attempt_id", "creator_id", "outcome_label"]],
                        on="attempt_id", how="left", validate="one_to_one")
    table["label"] = table["outcome_label"].map(label_for)
    table = table.fillna(0.0)
    return table, canonical_feature_cols()


class FirstWeekDatasetV2(Dataset):
    """One example per attempt. Raw files are loaded when the example is
    needed and cached in memory afterwards; nothing is written to disk."""

    def __init__(self, manifest_csv=MANIFEST, frame_stride=FRAME_STRIDE,
                 preload=True, n_workers=N_WORKERS, table=None,
                 keep_attempts=None):
        self.frame_stride = frame_stride
        self.feature_cols = canonical_feature_cols()
        self._vecs = {}  # attempt_id -> pooled feature vector (np.ndarray)
        if table is not None:
            self._init_from_table(table)
            return
        if preload:
            t, _ = build_attempt_table(manifest_csv, frame_stride, n_workers)
            self._init_from_table(t)
            return
        # lazy: index only (paths + labels); no raw file is opened yet
        with open(manifest_csv, newline="") as f:
            manifest = list(csv.DictReader(f))
        with open(TRAIN_ATTEMPTS, newline="") as f:
            attempts = pd.DataFrame(list(csv.DictReader(f)))
        self._videos = {}
        for m in manifest:
            self._videos.setdefault(m["attempt_id"], []).append(m)
        attempts = attempts[attempts["attempt_id"].isin(self._videos)]
        if keep_attempts is not None:
            attempts = attempts[attempts["attempt_id"].isin(keep_attempts)]
        attempts = attempts.reset_index(drop=True)
        self.attempt_ids = list(attempts["attempt_id"])
        self.creator_ids = list(attempts["creator_id"])
        self.outcome_labels = list(attempts["outcome_label"])
        self.y = torch.tensor([label_for(o) for o in self.outcome_labels],
                              dtype=torch.long)

    def _init_from_table(self, table):
        cols = [c for c in table.columns
                if c not in ("attempt_id", "creator_id", "outcome_label", "label")]
        self.feature_cols = cols
        self.attempt_ids = list(table["attempt_id"])
        self.creator_ids = list(table["creator_id"])
        self.outcome_labels = list(table["outcome_label"])
        self.y = torch.tensor(table["label"].values, dtype=torch.long)
        for aid, vec in zip(self.attempt_ids, table[cols].values):
            self._vecs[aid] = np.asarray(vec, dtype=np.float32)

    def _pooled_vector(self, attempt_id):
        """Load this attempt's videos from the raw files, pool to one
        vector, and cache it. Only used in lazy mode."""
        if attempt_id in self._vecs:
            return self._vecs[attempt_id]
        if attempt_id not in getattr(self, "_videos", {}):
            raise RuntimeError(
                f"attempt {attempt_id} has no manifest rows "
                "(dataset was built from a table, not from the manifest)")
        rows = [video_row(m, self.frame_stride)
                for m in self._videos[attempt_id]]
        pooled = _pool_video_frame(pd.DataFrame(rows))
        vec = (pooled.iloc[0].reindex(self.feature_cols)
               .fillna(0.0).values.astype(np.float32))
        self._vecs[attempt_id] = vec
        return vec

    def preload_all(self, n_workers=N_WORKERS):
        """Load every attempt's raw files now (same work as the build pass)."""
        manifest = [m for rows in self._videos.values() for m in rows]
        vid = _load_all_video_rows(manifest, self.frame_stride, n_workers)
        pooled = _pool_video_frame(vid)
        for _, r in pooled.iterrows():
            self._vecs[r["attempt_id"]] = (
                r.reindex(self.feature_cols).fillna(0.0).values.astype(np.float32))

    def __len__(self):
        return len(self.y)

    def __getitem__(self, i):
        aid = self.attempt_ids[i]
        vec = self._vecs.get(aid)
        if vec is None:
            vec = self._pooled_vector(aid)
        return {"x": torch.tensor(vec, dtype=torch.float32),
                "y": self.y[i],
                "attempt_id": aid,
                "creator_id": self.creator_ids[i],
                "outcome_label": self.outcome_labels[i]}


def creator_grouped_split(table, val_fraction=VAL_FRACTION, seed=SEED):
    rng = np.random.RandomState(seed)
    creators = np.array(sorted(table["creator_id"].unique()))
    rng.shuffle(creators)
    n_val = max(1, int(round(len(creators) * val_fraction)))
    val_creators = set(creators[:n_val])
    val = table[table["creator_id"].isin(val_creators)]
    train = table[~table["creator_id"].isin(val_creators)]
    return train, val


def _attempt_meta():
    """attempt_id / creator_id / outcome_label / label for train attempts
    that have window videos (metadata only — no raw files opened)."""
    with open(MANIFEST, newline="") as f:
        manifest = list(csv.DictReader(f))
    with open(TRAIN_ATTEMPTS, newline="") as f:
        attempts = pd.DataFrame(list(csv.DictReader(f)))
    meta = attempts[attempts["attempt_id"].isin(
        {m["attempt_id"] for m in manifest})].reset_index(drop=True)
    meta["label"] = meta["outcome_label"].map(label_for)
    return meta


def get_dataloaders(batch_size=16, val_fraction=VAL_FRACTION, seed=SEED,
                    num_workers=0, frame_stride=FRAME_STRIDE, preload=True,
                    table=None):
    if preload:
        if table is None:
            table, _ = build_attempt_table(frame_stride=frame_stride)
        train_table, val_table = creator_grouped_split(table, val_fraction, seed)
        train_ds = FirstWeekDatasetV2(table=train_table)
        val_ds = FirstWeekDatasetV2(table=val_table)
    else:
        meta = _attempt_meta()
        train_meta, val_meta = creator_grouped_split(meta, val_fraction, seed)
        train_ds = FirstWeekDatasetV2(
            frame_stride=frame_stride, preload=False,
            keep_attempts=set(train_meta["attempt_id"]))
        val_ds = FirstWeekDatasetV2(
            frame_stride=frame_stride, preload=False,
            keep_attempts=set(val_meta["attempt_id"]))
    return (DataLoader(train_ds, batch_size=batch_size, shuffle=True,
                       num_workers=num_workers),
            DataLoader(val_ds, batch_size=batch_size, shuffle=False,
                       num_workers=num_workers)), (train_ds, val_ds)


def main():
    table, _ = build_attempt_table()
    print(f"attempts in dataset: {len(table)}")
    feat_cols = [c for c in table.columns
                 if c not in ("attempt_id", "creator_id", "outcome_label", "label")]
    print(f"feature columns: {len(feat_cols)}")
    print(f"label distribution (1=completed, 0=other): {table['label'].value_counts().to_dict()}")
    print(f"outcome labels: {table['outcome_label'].value_counts().to_dict()}")
    print(f"creators: {table['creator_id'].nunique()}")
    zero_cols = [c for c in feat_cols if (table[c] == 0).all()]
    if zero_cols:
        print(f"all-zero feature columns (no signal in this data): {zero_cols}")
    # Leakage checks
    with open(SEALED_ATTEMPTS, newline="") as f:
        sealed_ids = {r["attempt_id"] for r in csv.DictReader(f)}
    leaked = set(table["attempt_id"]) & sealed_ids
    assert not leaked, f"SEALED LEAK: {leaked}"
    print("leakage check: no sealed attempt in the dataset — PASS")
    train_table, val_table = creator_grouped_split(table)
    overlap = (set(train_table["creator_id"]) & set(val_table["creator_id"]))
    assert not overlap, f"train/val creator overlap: {overlap}"
    print(f"creator-grouped split: train {len(train_table)} attempts "
          f"({train_table['creator_id'].nunique()} creators), "
          f"val {len(val_table)} attempts ({val_table['creator_id'].nunique()} creators) — PASS")
    (train_loader, val_loader), _ = get_dataloaders(batch_size=16, table=table)
    batch = next(iter(train_loader))
    print(f"train batch: x {tuple(batch['x'].shape)}, y {tuple(batch['y'].shape)}, "
          f"labels in batch: {batch['y'].tolist()}")
    # Lazy spot-check: a fresh Dataset with no preload loads one example's
    # raw files on demand.
    lazy_ds = FirstWeekDatasetV2(preload=False)
    ex = lazy_ds[0]
    print(f"lazy check: fetched 1 example without preloading — "
          f"x {tuple(ex['x'].shape)}, attempt {ex['attempt_id']}")
    assert tuple(ex["x"].shape) == (len(feat_cols),)
    print("SMOKE TEST PASS")


if __name__ == "__main__":
    main()
