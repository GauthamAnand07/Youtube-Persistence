"""Read and pool the video content available in each observation window."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import partial
from html import unescape
import re
from time import monotonic

import numpy as np
import pandas as pd


CAPTION_SUFFIXES = (".local-whisper.srt", ".en-orig.srt", ".en.srt",
                    ".en-orig.vtt", ".en.vtt", ".srt", ".vtt")
BRACKET_ID = re.compile(r"\[([A-Za-z0-9_-]{11})\]")
TOKEN = re.compile(r"\b\w\w+\b")
FACE_FEATURE = re.compile(r"AU\d{2}_[rc]|gaze_angle_[xy]|pose_R[xyz]")
JOINTS = {
    "right_elbow": ("RShoulder", "RElbow", "RWrist"),
    "left_elbow": ("LShoulder", "LElbow", "LWrist"),
    "right_knee": ("RHip", "RKnee", "RAnkle"),
    "left_knee": ("LHip", "LKnee", "LAnkle"),
}


def asset_index(folder, suffixes):
    """Index extractor filenames (ID.csv) and download filenames ([ID].en.srt)."""
    matches = {}
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        for rank, suffix in enumerate(suffixes):
            if path.name.lower().endswith(suffix):
                break
        else:
            continue
        stem = path.name[:-len(suffix)]
        ids = BRACKET_ID.findall(stem)
        video_id = ids[-1] if ids else stem
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            previous = matches.get(video_id)
            if previous is None or rank < previous[0]:
                matches[video_id] = rank, path
    return {video_id: path for video_id, (_, path) in matches.items()}


def read_caption(path):
    if path is None:
        return ""
    cues = []
    for block in re.split(r"\n[ \t]*\n", path.read_text(encoding="utf-8-sig", errors="replace")):
        lines = block.splitlines()
        timestamp = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timestamp is None:
            continue
        cue = unescape(re.sub(r"<[^>]+>", "", " ".join(lines[timestamp + 1:]))).strip()
        if cue and (not cues or cue != cues[-1]):
            cues.append(cue)
    return " ".join(cues)


def summary(values, name):
    values = pd.to_numeric(values, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if values.empty:
        return {}
    return {f"{name}_mean": float(values.mean()), f"{name}_std": float(values.std(ddof=0))}


def read_face(path, stride):
    if path is None:
        return {}
    columns = lambda name: FACE_FEATURE.fullmatch(name.strip()) or name.strip() in {"success", "confidence"}
    frame = pd.read_csv(path, usecols=columns).rename(columns=str.strip).iloc[::stride]
    if "success" in frame:
        frame = frame[pd.to_numeric(frame["success"], errors="coerce") == 1]
    if "confidence" in frame:
        frame = frame[pd.to_numeric(frame["confidence"], errors="coerce") >= 0.8]
    features = {}
    for name in sorted(frame.columns):
        if FACE_FEATURE.fullmatch(name):
            features.update(summary(frame[name], f"visual_face_{name}"))
    return features


def read_pose(path):
    if path is None:
        return {}
    joint_columns = {f"{point}_{field}" for points in JOINTS.values()
                     for point in points for field in ("x", "y", "confidence")}
    use = joint_columns | {"frame_index", "mean_confidence"}
    frame = pd.read_csv(path, usecols=lambda name: name in use)
    if not {"frame_index", "mean_confidence"}.issubset(frame.columns):
        return {}
    frame = frame.sort_values("mean_confidence", ascending=False, kind="stable")
    frame = frame.drop_duplicates("frame_index")
    features = {}
    for name, points in JOINTS.items():
        confidence = [f"{point}_confidence" for point in points]
        xy = [[f"{point}_x", f"{point}_y"] for point in points]
        required = confidence + [col for pair in xy for col in pair]
        if not set(required).issubset(frame.columns):
            continue
        valid = frame.loc[(frame[confidence] >= 0.2).all(axis=1)]
        a, b, c = [valid[pair].to_numpy(dtype=float) for pair in xy]
        left, right = a - b, c - b
        norms = np.linalg.norm(left, axis=1) * np.linalg.norm(right, axis=1)
        present = norms > 0
        cosines = (left[present] * right[present]).sum(axis=1) / norms[present]
        angles = np.degrees(np.arccos(np.clip(cosines, -1, 1)))
        features.update(summary(pd.Series(angles), f"visual_pose_{name}"))
    return features


def extract_video(job, stride):
    video_id, caption_path, face_path, pose_path = job
    result = {"youtube_id": video_id, "caption": "", "face_ok": False, "pose_ok": False}
    for kind, path, load in (
        ("caption", caption_path, read_caption),
        ("face", face_path, partial(read_face, stride=stride)),
        ("pose", pose_path, read_pose),
    ):
        try:
            value = load(path)
        except (OSError, ValueError, pd.errors.ParserError) as error:
            raise RuntimeError(f"Cannot read {kind} file {path}: {error}") from error
        if kind == "caption":
            result["caption"] = value if TOKEN.search(value) else ""
        else:
            result[f"{kind}_ok"] = bool(value)
            result.update(value)
    return result


def content_features(videos, root, stride, workers, progress, *, include_visual=True):
    if not root.is_dir():
        raise FileNotFoundError(f"Channel directory missing: {root}. Pass --channel-root or use --posting-only.")
    jobs = []
    channels = videos.groupby("creator_id", sort=False)
    progress("channels_indexed", 0, channels.ngroups)
    next_update = monotonic() + 15
    for completed, (creator, rows) in enumerate(channels, start=1):
        channel = root / creator
        caption = asset_index(channel / "subtitles", CAPTION_SUFFIXES)
        face = asset_index(channel / "features" / "openface", (".csv",)) if include_visual else {}
        pose = asset_index(channel / "features" / "openpose" / "csv", (".csv",)) if include_visual else {}
        for video in rows["youtube_id"].unique():
            jobs.append((video, caption.get(video), face.get(video), pose.get(video)))
        if completed == channels.ngroups or monotonic() >= next_update:
            progress("channels_indexed", completed, channels.ngroups)
            next_update = monotonic() + 15

    results = []
    progress("videos_extracted", 0, len(jobs))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(extract_video, job, stride) for job in jobs}
        while pending:
            deadline = monotonic() + 15
            while pending:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    break
                done, pending = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
                results.extend(future.result() for future in done)
            progress("videos_extracted", len(results), len(jobs))
    return pd.DataFrame(results).sort_values("youtube_id").reset_index(drop=True)
