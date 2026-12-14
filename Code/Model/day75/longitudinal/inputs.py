"""Build posting, latest-content and within-attempt change features."""
import numpy as np
import pandas as pd

from embeddings import embed_captions
from features import content_features


POSTING = ["age_days", "uploads_to_date", "active_dates", "uploads_last7",
           "days_since_latest_upload", "days_since_prior_upload", "mean_gap_days", "max_gap_days"]


def posting_features(past, current, date):
    unique_days = past.upload_date.drop_duplicates()
    prior = unique_days[unique_days < date]
    gaps = unique_days.diff().dt.days.dropna()
    return {
        "uploads_to_date": len(past),
        "active_dates": len(unique_days),
        "uploads_last7": int(past.upload_date.gt(date - pd.Timedelta(days=7)).sum()),
        "days_since_latest_upload": (date - current.upload_date.max()).days,
        "days_since_prior_upload": (date - prior.max()).days if len(prior) else np.nan,
        "mean_gap_days": gaps.mean(),
        "max_gap_days": gaps.max(),
    }


def cosine_distance(left, right):
    left, right = left.to_numpy(), right.to_numpy()
    denom = np.linalg.norm(left) * np.linalg.norm(right)
    if np.isfinite(denom) and denom > 0:
        return float(1 - np.clip(np.dot(left, right) / denom, -1, 1))
    return np.nan


def comparison_inputs(anchors, uploads, options, progress, encoder):
    limits = anchors.groupby("attempt_id")["anchor_date"].max()
    uploads = uploads[uploads.upload_date.le(uploads.attempt_id.map(limits))].copy()
    if options.suite != "posting":
        content = content_features(uploads, options.channel_root, options.frame_stride, options.workers,
                                   progress, include_visual=options.suite == "all")
        content = embed_captions(content, encoder, progress)
        uploads = uploads.merge(content, on="youtube_id", validate="one_to_one")

    columns = {"posting": POSTING}
    prefixes = {"sentence": "embed_", "face": "visual_face_", "pose": "visual_pose_"}
    for name, prefix in prefixes.items():
        columns[name] = [column for column in uploads if column.startswith(prefix)]
    columns["sentence_change"] = ["sentence_distance"]
    for name in ("face", "pose"):
        columns[f"{name}_change"] = [f"change_{column}" for column in columns[name]]

    histories = dict(tuple(uploads.groupby("attempt_id", sort=False)))
    features = []
    for row in anchors.itertuples():
        history = histories[row.attempt_id]
        if pd.notna(row.youtube_id):
            # Upload times are dates. Only this video and earlier dates are observable inputs.
            current = history[history.youtube_id.eq(row.youtube_id)]
            past = history[history.upload_date.lt(row.anchor_date) | history.youtube_id.eq(row.youtube_id)]
        else:
            past = history[history.upload_date.le(row.anchor_date)]
            current = past[past.upload_date.eq(past.upload_date.max())]
        inputs = posting_features(past, current, row.anchor_date)
        previous = past[past.upload_date.lt(current.upload_date.min())]
        for name in prefixes:
            keys = columns[name]
            latest = current[keys].mean()
            prior = previous[keys].mean()
            inputs.update(latest.to_dict())
            inputs[f"has_{name}"] = bool(latest.notna().any())
            if name == "sentence":
                inputs["sentence_distance"] = cosine_distance(latest, prior)
            else:
                inputs.update({f"change_{key}": value for key, value in (latest - prior).items()})
        features.append(inputs)
    table = pd.concat([anchors.reset_index(drop=True), pd.DataFrame(features)], axis=1)
    required = {"posting": [], "text": ["has_sentence"], "all": ["has_sentence", "has_face", "has_pose"]}
    flags = required[options.suite]
    matched = table[table[flags].all(axis=1)].reset_index(drop=True)
    return matched, columns, {flag: int((~table[flag]).sum()) for flag in required["all"]}
