#!/usr/bin/env python3
"""Split the attempt dataset into train and sealed test sets, by creator.

Rewritten 2026-11-18 for the restructured layout. Changes vs the original
(create_strict_holdout_split.py, now in archive_2026-11-18/):
  1. Reads the rebuilt combined files from Code/Model/Attempt Manifest/
     (was Code/Data Analysis/Attempt Dataset/challenge_attempts.csv and
     video_attempt_assignments.csv).
  2. Writes into Code/Model/Dataset Split/test/ and train/ with test_/
     train_ prefixes (was sealed_final_test_only/ and train_only/ with
     unprefixed names).
  3. Backs up the existing Dataset Split/ folder before overwriting it
     (the original backed up the source folder, which this script never
     modifies).
  4. The self-copy line is dropped: this script lives in Code/Model/
     under its own name, so it no longer writes a copy of itself into
     the data folder.

The holdout list is hardcoded (the same 11 sealed creators), so a re-run
selects exactly the same creators. Matching is by normalized name
(letters and digits only, lowercased), so the '#' suffixes and curly vs
straight apostrophes in folder names do not matter.

Expected output: 11 requested, 11 matched, 0 unmatched, 79 train
creators / 94 attempts, 11 test creators / 13 attempts, overlap 0, PASS.
"""

from pathlib import Path
from datetime import datetime
import shutil
import pandas as pd

BASE = Path('/home/ganand/Documents/Youtube-Persistence/Code/Model/Attempt Manifest')
OUT = Path('/home/ganand/Documents/Youtube-Persistence/Code/Model/Dataset Split')
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = OUT.parent / f"Dataset Split Backup {stamp}"
if OUT.exists():
    shutil.copytree(OUT, backup)
holdout = ["The Runner's High", "What Rissa Knows", "Andrew Ipe", "Kiran desi fitness", "KD Diaries", "Aiden Escobedo", "WeOneFam", "Disciplined Faith", "Andrew Kim M.D.", "NENE'S MUNCHIES", "HOLY FIT"]

def norm(x):
    return "".join(ch for ch in str(x).strip().casefold() if ch.isalnum())

attempts = pd.read_csv(BASE / "combined_challenge_attempts.csv")
videos = pd.read_csv(BASE / "combined_video_attempt_assignments.csv")
manual = pd.read_csv(BASE / "manual_review_attempts.csv")
actual = {norm(x): x for x in attempts.creator_id.dropna().unique()}
matched = {norm(x): actual[norm(x)] for x in holdout if norm(x) in actual}
unmatched = [x for x in holdout if norm(x) not in actual]
keys = set(matched)
train = OUT / "train"
test = OUT / "test"
train.mkdir(parents=True, exist_ok=True)
test.mkdir(parents=True, exist_ok=True)
for df, name in [(attempts, "challenge_attempts.csv"), (videos, "video_attempt_assignments.csv"), (manual, "manual_review_attempts.csv")]:
    mask = df.creator_id.map(norm).isin(keys)
    df.loc[~mask].to_csv(train / ("train_" + name), index=False)
    df.loc[mask].to_csv(test / ("test_" + name), index=False)
(train / "DO_NOT_INCLUDE_TEST_CREATORS.txt").write_text("These files exclude all sealed final-test creators. Do not merge test into training.\n")
(test / "HOLDOUT_CREATORS.txt").write_text("\n".join(holdout) + "\n")
train_attempts = pd.read_csv(train / "train_challenge_attempts.csv")
test_attempts = pd.read_csv(test / "test_challenge_attempts.csv")
overlap = set(train_attempts.creator_id.map(norm)) & set(test_attempts.creator_id.map(norm))
report = "\n".join([f"Backup: {backup}", f"Requested holdout creators: {len(holdout)}", f"Matched holdout creators: {len(matched)}", f"Unmatched names: {unmatched}", f"Training creators: {train_attempts.creator_id.nunique()}", f"Training attempts: {len(train_attempts)}", f"Test creators: {test_attempts.creator_id.nunique()}", f"Test attempts: {len(test_attempts)}", f"Creator overlap: {len(overlap)}", f"Validation: {'PASS' if not overlap and not unmatched else 'REVIEW'}"])
(OUT / "split_report.txt").write_text(report + "\n")
print(report)
