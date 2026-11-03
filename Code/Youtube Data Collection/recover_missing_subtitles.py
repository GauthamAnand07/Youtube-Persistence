#!/usr/bin/env python3
"""Audit stored videos and recover missing English subtitles without redownloading video."""
from __future__ import annotations

import csv
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path("/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads")
STATE = Path("/mnt/storage/data/75hard/subtitle_recovery")
REPORT = STATE / "subtitle_status.csv"
LOG = STATE / "recovery.log"
VIDEO_ID = re.compile(r"\[([A-Za-z0-9_-]{11})\]")
SUB_EXTS = {".srt", ".vtt", ".ass", ".lrc", ".sbv", ".ttml"}


def video_id(path: Path) -> str | None:
    matches = VIDEO_ID.findall(path.name)
    return matches[-1] if matches else None


def subtitle_ids(channel: Path) -> set[str]:
    folder = channel / "subtitles"
    if not folder.is_dir():
        return set()
    found = set()
    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in SUB_EXTS:
            found.update(VIDEO_ID.findall(path.name))
    return found


def audit():
    rows = []
    for video in sorted(ROOT.glob("*/videos/*.mp4")):
        vid = video_id(video)
        channel = video.parent.parent
        rows.append({
            "channel": channel.name,
            "youtube_id": vid or "",
            "video": str(video),
            "subtitle_dir": str(channel / "subtitles"),
            "status": "present" if vid and vid in subtitle_ids(channel) else ("missing" if vid else "invalid_video_name"),
            "detail": "",
        })
    return rows


def log(message: str):
    stamp = datetime.now().isoformat(timespec="seconds")
    line = f"{stamp} {message}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def recover(row):
    vid = row["youtube_id"]
    video = Path(row["video"])
    outdir = Path(row["subtitle_dir"])
    outdir.mkdir(parents=True, exist_ok=True)
    template = str(outdir / (video.stem + ".%(language)s.%(ext)s"))
    command = [
        "yt-dlp", "--skip-download", "--ignore-config", "--no-warnings",
        "--write-subs", "--write-auto-subs", "--sub-langs", "en.*,en",
        "--sub-format", "srt/best", "--convert-subs", "srt",
        "--retries", "3", "--fragment-retries", "3", "-o", template,
        f"https://www.youtube.com/watch?v={vid}",
    ]
    log(f"START {row['channel']} {vid}")
    proc = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    now_present = vid in subtitle_ids(video.parent.parent)
    row["status"] = "recovered" if now_present else "unavailable"
    tail = " | ".join(proc.stdout.strip().splitlines()[-4:])
    row["detail"] = tail[:2000]
    log(f"{row['status'].upper()} {row['channel']} {vid} rc={proc.returncode}")
    return row


def write_report(rows):
    fields = ["channel", "youtube_id", "video", "subtitle_dir", "status", "detail"]
    with REPORT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    STATE.mkdir(parents=True, exist_ok=True)
    rows = audit()
    missing = [row for row in rows if row["status"] == "missing"]
    log(f"AUDIT total={len(rows)} present={len(rows)-len(missing)} missing={len(missing)}")
    write_report(rows)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(recover, row): row for row in missing}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as error:
                row = futures[future]
                row["status"] = "error"
                row["detail"] = repr(error)
                log(f"ERROR {row['channel']} {row['youtube_id']} {error!r}")
            write_report(rows)
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    log("FINAL " + " ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    return 0 if not counts.get("error") else 1


if __name__ == "__main__":
    sys.exit(main())
