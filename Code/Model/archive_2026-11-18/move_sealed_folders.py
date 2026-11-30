#!/usr/bin/env python3
"""Move the 11 sealed holdout creator folders from channel_downloads/
to channel_downloads_test/.

Safety:
  - Pre-flight: all 11 folders must resolve in the source; destination
    must not exist or must be empty; no name collisions. Any failure
    aborts before moving anything.
  - Prints the full plan (folder, files, GB) and asks you to type MOVE
    before moving anything.
  - Same filesystem, so each folder move is a rename (fast, atomic).
  - After the move, verifies per folder: gone from source, present in
    destination, file count and total bytes match the before counts.
  - Writes channel_downloads_test/sealed_move_map.json with the
    old -> new folder paths (needed later to remap the stale paths in
    video_attempt_assignments.csv for final evaluation).
  - If a move fails midway, stops and reports which folders moved and
    which did not. Nothing is deleted.
"""

import json
import os
import shutil
from pathlib import Path

ROOT = Path("/mnt/storage/data/75hard/Youtube Data Collection")
SRC = ROOT / "channel_downloads"
DST = ROOT / "channel_downloads_test"

# Folder names on disk (from the check run 2026-11-18). Two have quirks:
# "Andrew Kim M.D#" (trailing #) and "NENE’S MUNCHIES#" (curly apostrophe + #).
SEALED_FOLDERS = [
    "The Runner's High",
    "What Rissa Knows",
    "Andrew Ipe",
    "Kiran desi fitness",
    "KD Diaries",
    "Aiden Escobedo",
    "WeOneFam",
    "Disciplined Faith",
    "Andrew Kim M.D#",
    "NENE’S MUNCHIES#",
    "HOLY FIT",
]

MAP_FILE = DST / "sealed_move_map.json"


def normalize(name):
    return (
        name.lower()
        .replace("_", " ")
        .replace("-", " ")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .rstrip("# ")
        .strip()
    )


def resolve_folder(name, folders):
    if name in folders:
        return name
    target = normalize(name)
    for f in folders:
        if normalize(f) == target:
            return f
    return None


def count_tree(path):
    total_files = 0
    total_bytes = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        total_files += len(filenames)
        for fn in filenames:
            try:
                total_bytes += (Path(dirpath) / fn).stat().st_size
            except OSError:
                pass
    return total_files, total_bytes


def main():
    print(f"source:      {SRC}")
    print(f"destination: {DST}")
    print()

    if not SRC.is_dir():
        print("ERROR: source folder not found - aborting, nothing moved.")
        return

    folders = sorted(p.name for p in SRC.iterdir() if p.is_dir())

    # Pre-flight 1: resolve all 11 folders.
    resolved = {}
    for name in SEALED_FOLDERS:
        folder = resolve_folder(name, folders)
        if folder is None:
            print(f"ERROR: cannot find folder for sealed creator '{name}' - aborting, nothing moved.")
            return
        resolved[name] = folder

    # Pre-flight 2: destination must not exist, or be empty.
    if DST.exists():
        if not DST.is_dir():
            print("ERROR: destination exists and is not a folder - aborting, nothing moved.")
            return
        existing = sorted(p.name for p in DST.iterdir())
        if existing:
            print(f"ERROR: destination already exists and is not empty ({existing}) - aborting, nothing moved.")
            return

    # Pre-flight 3: no name collisions in destination.
    for folder in resolved.values():
        if (DST / folder).exists():
            print(f"ERROR: '{folder}' already exists in destination - aborting, nothing moved.")
            return

    # Count everything before the move.
    before = {}
    grand_files = 0
    grand_bytes = 0
    for name, folder in resolved.items():
        n_files, n_bytes = count_tree(SRC / folder)
        before[folder] = (n_files, n_bytes)
        grand_files += n_files
        grand_bytes += n_bytes

    print("PLAN - these 11 folders will move:")
    for name, folder in resolved.items():
        n_files, n_bytes = before[folder]
        note = "" if folder == name else f"  (listed as '{name}')"
        print(f"  {folder}: {n_files} files, {n_bytes / 1e9:.2f} GB{note}")
    print(f"TOTAL: {grand_files} files, {grand_bytes / 1e9:.2f} GB")
    print(f"from: {SRC}")
    print(f"to:   {DST}")
    print()

    answer = input("Type MOVE to move these 11 folders: ").strip()
    if answer != "MOVE":
        print("Aborted - nothing moved.")
        return

    DST.mkdir(parents=True, exist_ok=True)

    moved = []
    failed = []
    for name, folder in resolved.items():
        try:
            shutil.move(str(SRC / folder), str(DST / folder))
            moved.append(folder)
            print(f"moved: {folder}")
        except OSError as e:
            failed.append((folder, str(e)))
            print(f"FAILED: {folder}: {e}")
            break

    print()
    print("VERIFYING...")
    all_ok = True
    results = {}
    for folder in moved:
        n_files, n_bytes = count_tree(DST / folder)
        still_in_src = (SRC / folder).exists()
        exp_files, exp_bytes = before[folder]
        ok = (not still_in_src) and n_files == exp_files and n_bytes == exp_bytes
        all_ok = all_ok and ok
        results[folder] = {
            "old_path": str(SRC / folder),
            "new_path": str(DST / folder),
            "files_before": exp_files,
            "files_after": n_files,
            "bytes_before": exp_bytes,
            "bytes_after": n_bytes,
            "gone_from_source": not still_in_src,
            "verified": ok,
        }
        status = "OK" if ok else "MISMATCH"
        print(f"  {folder}: {status} (files {n_files}/{exp_files}, bytes {n_bytes}/{exp_bytes}, gone from source: {not still_in_src})")

    remaining = sorted(p.name for p in SRC.iterdir() if p.is_dir())
    print(f"creator folders left in channel_downloads: {len(remaining)} (was {len(folders)})")

    move_map = {
        "moved_from": str(SRC),
        "moved_to": str(DST),
        "folders": results,
        "all_verified": all_ok and not failed,
    }
    with open(MAP_FILE, "w") as f:
        json.dump(move_map, f, indent=2)
    print(f"path map written to: {MAP_FILE}")
    print()
    if failed:
        print(f"MOVE INCOMPLETE: {len(moved)}/11 moved, failed on {failed[0][0]}: {failed[0][1]}")
        print("Folders already moved are safe in the destination; the rest are untouched in the source.")
    elif all_ok:
        print("MOVE COMPLETE - all 11 folders verified in the destination.")
    else:
        print("MOVE DONE BUT VERIFICATION FAILED on at least one folder - check the lines above.")
        print("Nothing was deleted; compare the before/after counts per folder.")


if __name__ == "__main__":
    main()
