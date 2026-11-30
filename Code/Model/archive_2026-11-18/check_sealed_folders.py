#!/usr/bin/env python3
"""Read-only check before moving the 11 sealed holdout creators
from channel_downloads/ to channel_downloads_test/.

Prints, for each sealed creator:
  - the folder name found on disk
  - file counts per subfolder and total size
Also prints:
  - whether the destination folder already exists and what is in it
  - the full list of creator folders, with the 11 sealed ones marked
  - the total videos/ count across sealed folders (expected: 374)

Does NOT move, copy or delete anything.
"""

import os
from pathlib import Path

ROOT = Path("/mnt/storage/data/75hard/Youtube Data Collection")
SRC = ROOT / "channel_downloads"
DST = ROOT / "channel_downloads_test"

SEALED = [
    "The Runner's High",
    "What Rissa Knows",
    "Andrew Ipe",
    "Kiran desi fitness",
    "KD Diaries",
    "Aiden Escobedo",
    "WeOneFam",
    "Disciplined Faith",
    "Andrew Kim M.D.",
    "NENE'S MUNCHIES",
    "HOLY FIT",
]

EXPECTED_SEALED_VIDEOS = 374  # from the split report (holdout videos)


def normalize(name):
    return name.lower().replace("_", " ").replace("-", " ").strip()


def find_folder(creator, folders):
    if creator in folders:
        return creator
    target = normalize(creator)
    for f in folders:
        if normalize(f) == target:
            return f
    return None


def count_tree(path):
    by_sub = {}
    total_files = 0
    total_bytes = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        rel = Path(dirpath).relative_to(path)
        key = str(rel) if str(rel) != "." else "(root)"
        by_sub[key] = by_sub.get(key, 0) + len(filenames)
        total_files += len(filenames)
        for fn in filenames:
            try:
                total_bytes += (Path(dirpath) / fn).stat().st_size
            except OSError:
                pass
    return total_files, total_bytes, by_sub


def main():
    print(f"source:      {SRC}")
    print(f"destination: {DST}")
    print(f"destination exists: {DST.exists()}")
    if DST.exists():
        items = sorted(p.name for p in DST.iterdir())
        print(f"destination contents ({len(items)} items): {items}")
        if items:
            print("WARNING: destination is not empty - the move script will refuse to use it.")
    print()

    if not SRC.is_dir():
        print("ERROR: source folder not found")
        return

    folders = sorted(p.name for p in SRC.iterdir() if p.is_dir())
    print(f"creator folders in channel_downloads: {len(folders)}")
    print()

    matched = {}
    unmatched = []
    for creator in SEALED:
        folder = find_folder(creator, folders)
        if folder is None:
            unmatched.append(creator)
        else:
            matched[creator] = folder

    print(f"sealed creators matched to a folder: {len(matched)}/11")
    for creator in unmatched:
        print(f"  NO MATCH ON DISK: {creator}")
    print()

    print("all creator folders (sealed ones marked *):")
    sealed_folders = set(matched.values())
    for f in folders:
        mark = " *" if f in sealed_folders else ""
        print(f"  {f}{mark}")
    print()

    grand_files = 0
    grand_bytes = 0
    grand_videos = 0
    for creator in SEALED:
        folder = matched.get(creator)
        if folder is None:
            continue
        n_files, n_bytes, by_sub = count_tree(SRC / folder)
        n_videos = by_sub.get("videos", 0)
        grand_files += n_files
        grand_bytes += n_bytes
        grand_videos += n_videos
        print(f"{creator} -> '{folder}': {n_files} files, {n_bytes / 1e9:.2f} GB, videos/ = {n_videos}")
        for sub, cnt in sorted(by_sub.items()):
            print(f"    {sub}: {cnt}")

    print()
    print(f"TOTAL sealed: {grand_files} files, {grand_bytes / 1e9:.2f} GB, videos/ = {grand_videos}")
    print(f"expected sealed videos (split report): {EXPECTED_SEALED_VIDEOS}")
    print(f"videos match expected: {grand_videos == EXPECTED_SEALED_VIDEOS}")
    print()
    print("CHECK ONLY - nothing was moved, copied or deleted.")


if __name__ == "__main__":
    main()
