"""Load development manifests and aggregate one feature row per attempt."""
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from embeddings import embed_captions
from features import content_features


MODEL_DIR = Path(__file__).resolve().parents[1]
CHANNEL_ROOT = Path("/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads")
ASSUMED_NONCOMPLETION = "no_explicit_stopping_acknowledgment"
LABELS = {
    "completed_or_day_75": 1,
    "explicitly_quit_or_stopped": 0,
    "restarted": 0,
    ASSUMED_NONCOMPLETION: 0,
}
POSTING = ["posting_videos", "posting_active_days", "posting_first_day",
           "posting_last_day", "posting_max_gap", "posting_mean_gap"]


def load_development(split_dir, max_day, window_origin="manifest"):
    train = split_dir / "train"
    attempts = pd.read_csv(train / "train_challenge_attempts.csv")
    videos = pd.read_csv(train / "train_video_attempt_assignments.csv", dtype={"youtube_id": str})
    if window_origin == "first-upload":
        dates = pd.to_datetime(videos["upload_date"], format="%Y-%m-%d", errors="coerce")
        if dates.isna().any():
            raise ValueError("First-upload windows require a valid upload date for every assignment.")
        starts = dates.groupby(videos["attempt_id"]).transform("min")
        videos["relative_day"] = (dates - starts).dt.days + 1
    videos = videos.loc[videos["relative_day"].between(1, max_day),
                        ["attempt_id", "creator_id", "youtube_id", "relative_day"]]
    videos = videos.sort_values(["relative_day", "youtube_id"]).reset_index(drop=True)
    if videos["youtube_id"].isna().any() or videos["youtube_id"].duplicated().any():
        raise ValueError("Development videos need unique, nonempty YouTube IDs.")
    joined = videos.merge(attempts[["attempt_id", "creator_id"]], on="attempt_id",
                          validate="many_to_one", suffixes=("", "_attempt"))
    if len(joined) != len(videos) or not joined["creator_id"].eq(joined["creator_id_attempt"]).all():
        raise ValueError("A development video has no matching attempt and creator.")
    return attempts, videos


def posting_features(days):
    unique_days = np.unique(days)
    gaps = np.diff(unique_days)
    return dict(zip(POSTING, (len(days), len(unique_days), unique_days[0], unique_days[-1],
                              gaps.max() if gaps.size else 0, gaps.mean() if gaps.size else 0)))


def attempt_table(attempts, window, use_content):
    if window.empty:
        raise ValueError("No development uploads in the observation window.")
    by_attempt = {}
    visual = [col for col in window if col.startswith("visual_")]
    sentence = [col for col in window if col.startswith("embed_")]
    for attempt_id, rows in window.groupby("attempt_id", sort=False):
        features = posting_features(rows["relative_day"])
        if use_content:
            features.update(rows[visual + sentence].mean().to_dict())
            features["caption"] = "\n".join(rows.loc[rows["caption"].ne(""), "caption"])
            features["face_ok"] = bool(rows["face_ok"].any())
            features["pose_ok"] = bool(rows["pose_ok"].any())
        by_attempt[attempt_id] = features
    features = pd.DataFrame.from_dict(by_attempt, orient="index").rename_axis("attempt_id")
    with_window = attempts.merge(features, on="attempt_id", validate="one_to_one")
    labeled = with_window[with_window["outcome_label"].isin(LABELS)].copy()
    audit = {
        "attempts_in_development_manifest": len(attempts),
        "without_window_upload": len(attempts) - len(with_window),
        "window_outcomes": dict(Counter(with_window["outcome_label"])),
        "unresolved_in_window": len(with_window) - len(labeled),
        "label_eligible_with_window_upload": len(labeled),
        "assumed_noncompletion_in_window": int(labeled.outcome_label.eq(ASSUMED_NONCOMPLETION).sum()),
    }
    if use_content:
        labeled_window = window[window["attempt_id"].isin(labeled["attempt_id"])]
        audit.update({
            "videos_in_labeled_windows": len(labeled_window),
            "videos_with_caption": int(labeled_window["caption"].ne("").sum()),
            "videos_with_face_features": int(labeled_window["face_ok"].sum()),
            "videos_with_pose_features": int(labeled_window["pose_ok"].sum()),
            "labeled_attempts_without_caption": int(labeled["caption"].eq("").sum()),
            "labeled_attempts_without_face": int((~labeled["face_ok"]).sum()),
            "labeled_attempts_without_pose": int((~labeled["pose_ok"]).sum()),
        })
        labeled = labeled[labeled["caption"].ne("") & labeled["face_ok"] & labeled["pose_ok"]].copy()
    labeled["label"] = labeled["outcome_label"].map(LABELS)
    audit.update({"model_attempts": len(labeled), "model_creators": labeled["creator_id"].nunique(),
                  "model_outcomes": dict(Counter(labeled["outcome_label"]))})
    columns = {"posting": POSTING, "visual": visual, "sentence": sentence,
               "face": [col for col in visual if col.startswith("visual_face_")],
               "pose": [col for col in visual if col.startswith("visual_pose_")]}
    return labeled.reset_index(drop=True), audit, columns


def load_window_inputs(options, max_day, progress, encoder):
    attempts, videos = load_development(options.split_dir, max_day, options.window_origin)
    print(f"Loaded {len(attempts)} development attempts and {len(videos)} window uploads", flush=True)
    if not options.posting_only:
        labeled_ids = attempts.loc[attempts["outcome_label"].isin(LABELS), "attempt_id"]
        labeled_videos = videos[videos["attempt_id"].isin(labeled_ids)]
        if labeled_videos.empty:
            raise ValueError("No labeled videos in the requested windows.")
        print(f"Reading content for {len(labeled_videos)} labeled uploads using {options.workers} workers",
              flush=True)
        content = content_features(labeled_videos, options.channel_root, options.frame_stride,
                                   options.workers, progress)
        if options.sentence_embeddings:
            content = embed_captions(content, encoder, progress)
        videos = videos.merge(content, on="youtube_id", how="left", validate="one_to_one")
        videos["caption"] = videos["caption"].fillna("")
        for col in ("face_ok", "pose_ok"):
            videos[col] = videos[col].eq(True)
    return attempts, videos
