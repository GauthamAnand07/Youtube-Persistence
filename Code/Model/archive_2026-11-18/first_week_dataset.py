
import csv
import os

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, Dataset

BASE = "/home/ganand/Documents/Youtube-Persistence/Code"
CACHE = os.path.join(BASE, "Model", "first_week_video_features.csv")
TRAIN_ATTEMPTS = os.path.join(BASE, "Model", "Dataset Split", "train_only",
                              "challenge_attempts.csv")
SEALED_ATTEMPTS = os.path.join(BASE, "Model", "Dataset Split",
                               "sealed_final_test_only", "challenge_attempts.csv")

COMPLETED_LABEL = "completed_or_day_75"  # target = 1 iff outcome == this
VAL_FRACTION = 0.2
SEED = 42

ID_COLS = {"attempt_id", "creator_id", "youtube_id", "subtitle_variant",
           "openface_error", "openpose_error", "metadata_error",
           "op_status_state", "op_status_error"}


def label_for(outcome_label):
    return 1 if outcome_label == COMPLETED_LABEL else 0


def build_attempt_table(cache_csv=CACHE):
    """Pool per-video cache rows into one row per attempt. Returns a DataFrame
    with feature columns, label, outcome_label, attempt_id, creator_id."""
    if not os.path.exists(cache_csv):
        raise FileNotFoundError(
            f"feature cache not found: {cache_csv}\n"
            "Run build_first_week_features.py first.")
    vid = pd.read_csv(cache_csv)
    with open(TRAIN_ATTEMPTS, newline="") as f:
        attempts = pd.DataFrame(list(csv.DictReader(f)))
    numeric = [c for c in vid.columns
               if c not in ID_COLS and pd.api.types.is_numeric_dtype(vid[c])]
    grouped = vid.groupby("attempt_id")[numeric].mean()
    grouped["n_window_videos"] = vid.groupby("attempt_id").size()
    grouped["days_covered"] = vid.groupby("attempt_id")["relative_day"].nunique()
    grouped["total_words"] = vid.groupby("attempt_id")["word_count"].sum()
    grouped["mean_duration_sec"] = vid.groupby("attempt_id")["duration_sec"].mean()
    table = grouped.reset_index().merge(
        attempts[["attempt_id", "creator_id", "outcome_label"]],
        on="attempt_id", how="left", validate="one_to_one")
    table["label"] = table["outcome_label"].map(label_for)
    table = table.fillna(0.0)
    return table, numeric


class FirstWeekDataset(Dataset):
    def __init__(self, table, feature_cols):
        self.feature_cols = list(feature_cols)
        self.x = torch.tensor(table[self.feature_cols].values, dtype=torch.float32)
        self.y = torch.tensor(table["label"].values, dtype=torch.long)
        self.attempt_ids = list(table["attempt_id"])
        self.creator_ids = list(table["creator_id"])
        self.outcome_labels = list(table["outcome_label"])

    def __len__(self):
        return len(self.y)

    def __getitem__(self, i):
        return {"x": self.x[i], "y": self.y[i],
                "attempt_id": self.attempt_ids[i],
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


def get_dataloaders(batch_size=16, val_fraction=VAL_FRACTION, seed=SEED,
                    num_workers=0):
    table, numeric = build_attempt_table()
    feature_cols = [c for c in table.columns
                    if c not in ("attempt_id", "creator_id", "outcome_label", "label")
                    and pd.api.types.is_numeric_dtype(table[c])]
    train_table, val_table = creator_grouped_split(table, val_fraction, seed)
    train_ds = FirstWeekDataset(train_table, feature_cols)
    val_ds = FirstWeekDataset(val_table, feature_cols)
    return (DataLoader(train_ds, batch_size=batch_size, shuffle=True,
                       num_workers=num_workers),
            DataLoader(val_ds, batch_size=batch_size, shuffle=False,
                       num_workers=num_workers)), (train_ds, val_ds)


def main():
    table, _ = build_attempt_table()
    print(f"attempts in dataset: {len(table)}")
    print(f"feature columns: {len([c for c in table.columns if c not in ('attempt_id', 'creator_id', 'outcome_label', 'label')])}")
    print(f"label distribution (1=completed, 0=other): {table['label'].value_counts().to_dict()}")
    print(f"outcome labels: {table['outcome_label'].value_counts().to_dict()}")
    print(f"creators: {table['creator_id'].nunique()}")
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
    (train_loader, val_loader), _ = get_dataloaders(batch_size=16)
    batch = next(iter(train_loader))
    print(f"train batch: x {tuple(batch['x'].shape)}, y {tuple(batch['y'].shape)}, "
          f"labels in batch: {batch['y'].tolist()}")
    print("SMOKE TEST PASS")


if __name__ == "__main__":
    main()
