#!/usr/bin/env python3
"""Resumable OpenFace multi-face extraction for the 75 Hard dataset."""
import argparse, csv, fcntl, json, os, re, shlex, statistics, subprocess, sys, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

DATASET = Path("/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads")
EXE = Path("/mnt/storage/data/75hard/tools/OpenFace/build/bin/FaceLandmarkVidMulti")
OPENFACE_ROOT = Path("/mnt/storage/data/75hard/tools/OpenFace")
STATE_ROOT = Path("/mnt/storage/data/75hard/openface_batch")
YT_ID = re.compile(r"\[([A-Za-z0-9_-]{11})\]\.mp4$", re.I)
FLAGS = ["-2Dfp", "-3Dfp", "-pdmparams", "-pose", "-aus", "-gaze", "-q"]
AU_WARNING = "Multi-face AU estimates are experimental and may be less accurate."


def now(): return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temp.replace(path)


def video_id(path):
    match = YT_ID.search(path.name)
    return match.group(1) if match else None


def paths_for(item):
    out = Path(item["channel"]) / "features" / "openface"
    vid = item["youtube_id"]
    return {"dir": out, "csv": out/f"{vid}.csv", "details": out/f"{vid}_of_details.txt",
            "log": out/"logs"/f"{vid}.log", "status": out/"status"/f"{vid}.json"}


def validate_csv(path):
    if not path.is_file() or path.stat().st_size == 0: raise ValueError("CSV is missing or empty")
    rows = successes = 0
    confidences, tracks, by_frame = [], Counter(), defaultdict(set)
    with path.open(newline="", errors="replace") as handle:
        reader = csv.DictReader(handle, skipinitialspace=True)
        fields = {str(x).strip() for x in (reader.fieldnames or [])}
        required = {"frame", "face_id", "confidence", "success"}
        if not required <= fields: raise ValueError(f"CSV lacks columns: {sorted(required-fields)}")
        for raw in reader:
            row = {str(k).strip(): v for k, v in raw.items()}; rows += 1
            try:
                frame, face = int(float(row["frame"])), str(row["face_id"]).strip()
                success, confidence = int(float(row["success"])) == 1, float(row["confidence"])
            except (TypeError, ValueError) as exc: raise ValueError(f"bad CSV record {rows}: {exc}") from exc
            tracks[face] += 1
            if success:
                successes += 1; confidences.append(confidence); by_frame[frame].add(face)
    if not rows: raise ValueError("CSV has no records")
    face_counts = Counter(len(ids) for ids in by_frame.values())
    return {"rows": rows, "successful_rows": successes, "success_rate": successes/rows,
            "unique_tracks": len(tracks), "records_per_track": dict(sorted(tracks.items())),
            "frames_with_success": len(by_frame),
            "frames_with_2plus_faces": sum(n for faces,n in face_counts.items() if faces >= 2),
            "maximum_simultaneous_faces": max(face_counts, default=0),
            "successful_face_count_per_frame": dict(sorted(face_counts.items())),
            "confidence_mean": statistics.fmean(confidences) if confidences else None,
            "confidence_median": statistics.median(confidences) if confidences else None,
            "confidence_min": min(confidences) if confidences else None,
            "confidence_max": max(confidences) if confidences else None,
            "successful_rows_at_or_above_confidence": {str(t): sum(v >= t for v in confidences)
                                                         for t in (0.80,0.85,0.90,0.95)},
            "detections_filtered_or_deleted": 0}


def complete(item):
    p = paths_for(item)
    try:
        status = json.loads(p["status"].read_text())
        return status.get("state") == "complete" and p["details"].stat().st_size > 0 and bool(validate_csv(p["csv"]))
    except (OSError, ValueError, json.JSONDecodeError): return False


def prepare(args):
    if not DATASET.is_dir(): raise SystemExit(f"missing dataset: {DATASET}")
    if not EXE.is_file() or not os.access(EXE, os.X_OK): raise SystemExit(f"missing executable: {EXE}")
    items, unmatched = [], []
    channels = sorted(path for path in DATASET.iterdir() if path.is_dir())
    for channel in channels:
        folder = channel/"videos"
        if not folder.is_dir(): continue
        choices = []
        for path in sorted(folder.glob("*.mp4")):
            vid = video_id(path)
            if vid: choices.append((path, vid))
            else: unmatched.append(str(path))
        selected = choices if args.all else choices[:1]
        for path, vid in selected:
            items.append({"channel": str(channel), "channel_name": channel.name,
                          "video": str(path), "youtube_id": vid})
        if not args.all and len(items) >= args.limit: break
    if not args.all and len(items) < args.limit: raise SystemExit(f"only {len(items)} eligible channels")
    selection = "all eligible MP4 files" if args.all else "one bracketed-ID MP4 from each distinct channel"
    manifest = {"schema_version": 1, "created_at": now(), "dataset_root": str(DATASET),
                "openface_executable": str(EXE), "flags": FLAGS, "warnings": [AU_WARNING],
                "selection": selection, "unmatched_mp4": unmatched, "items": items}
    atomic_json(args.manifest, manifest)
    print(json.dumps({"manifest": str(args.manifest), "items": len(items),
                      "unmatched_mp4": len(unmatched), "selection": selection}, indent=2))


def process(item):
    p = paths_for(item)
    p["dir"].mkdir(parents=True, exist_ok=True); p["log"].parent.mkdir(parents=True, exist_ok=True)
    p["status"].parent.mkdir(parents=True, exist_ok=True)
    if complete(item): print(f"SKIP complete {item['youtube_id']} {item['channel_name']}", flush=True); return "skipped"
    status = {"state":"running", "started_at":now(), "youtube_id":item["youtube_id"],
              "channel":item["channel_name"], "video":item["video"], "csv":str(p["csv"]),
              "details":str(p["details"]), "log":str(p["log"]), "flags":FLAGS,
              "warnings":[AU_WARNING]}
    atomic_json(p["status"], status)
    cmd = [str(EXE), "-f", item["video"], "-out_dir", str(p["dir"]), "-of", item["youtube_id"], *FLAGS]
    print(f"START {item['youtube_id']} {item['channel_name']}", flush=True); started = time.monotonic()
    with p["log"].open("a", buffering=1) as log:
        log.write(f"\n[{now()}] command: {shlex.join(cmd)}\n")
        result = subprocess.run(cmd, cwd=OPENFACE_ROOT, stdout=log, stderr=subprocess.STDOUT, text=True)
    status.update(finished_at=now(), elapsed_seconds=round(time.monotonic()-started,3), return_code=result.returncode)
    try:
        if result.returncode: raise RuntimeError(f"OpenFace exited with code {result.returncode}")
        if not p["details"].is_file() or not p["details"].stat().st_size: raise RuntimeError("details missing or empty")
        status["statistics"] = validate_csv(p["csv"]); status["state"] = "complete"
        atomic_json(p["status"], status); print(f"DONE {item['youtube_id']} rows={status['statistics']['rows']}", flush=True)
        return "complete"
    except Exception as exc:
        status.update(state="failed", error=str(exc)); atomic_json(p["status"], status)
        print(f"FAILED {item['youtube_id']}: {exc}", flush=True); return "failed"


def run(args):
    manifest = json.loads(args.manifest.read_text()); STATE_ROOT.mkdir(parents=True, exist_ok=True)
    with (STATE_ROOT/"runner.lock").open("w") as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit("another OpenFace batch runner is active")
        lock.write(f"pid={os.getpid()} started={now()} manifest={args.manifest} workers={args.workers}\n"); lock.flush()
        counts = Counter()
        if args.workers == 1:
            counts.update(process(item) for item in manifest["items"])
        else:
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futures = [pool.submit(process, item) for item in manifest["items"]]
                for future in as_completed(futures):
                    counts[future.result()] += 1
    summary = {"finished_at":now(), "manifest":str(args.manifest), "counts":dict(counts),
               "warnings":[AU_WARNING], "items":[]}
    for item in manifest["items"]:
        entry = dict(item); status_path = paths_for(item)["status"]
        if status_path.is_file(): entry["status"] = json.loads(status_path.read_text())
        summary["items"].append(entry)
    atomic_json(args.manifest.with_name(args.manifest.stem+"_summary.json"), summary)
    print(json.dumps(summary["counts"], sort_keys=True), flush=True)
    if counts["failed"]: raise SystemExit(1)


def launch(args):
    if subprocess.run(["tmux","has-session","-t",args.session], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode == 0: raise SystemExit(f"tmux session exists: {args.session}")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    cmd = shlex.join([sys.executable,str(Path(__file__).resolve()),"run","--manifest",str(args.manifest),
                        "--workers",str(args.workers)])
    inner = f"set -o pipefail; {cmd} 2>&1 | tee -a {shlex.quote(str(args.log))}"
    subprocess.run(["tmux","new-session","-d","-s",args.session,"bash","-lc",inner], check=True)
    print(f"launched: {args.session}\nattach: tmux attach -t {args.session}\nlog: {args.log}")


def report(args):
    manifest = json.loads(args.manifest.read_text()); rows = []
    for item in manifest["items"]:
        status_path = paths_for(item)["status"]
        data = json.loads(status_path.read_text()) if status_path.is_file() else {}; st = data.get("statistics",{})
        rows.append({"youtube_id":item["youtube_id"], "channel":item["channel_name"],
                     "state":data.get("state","pending"), "rows":st.get("rows"),
                     "success_rate":st.get("success_rate"), "tracks":st.get("unique_tracks"),
                     "frames_2plus":st.get("frames_with_2plus_faces"),
                     "max_faces":st.get("maximum_simultaneous_faces"),
                     "confidence_mean":st.get("confidence_mean")})
    print(json.dumps(rows, indent=2))


def parser():
    p = argparse.ArgumentParser(description="Resumable OpenFace multi-face extraction")
    sub = p.add_subparsers(dest="command", required=True)
    x = sub.add_parser("prepare"); mode = x.add_mutually_exclusive_group(required=True); mode.add_argument("--limit",type=int); mode.add_argument("--all",action="store_true"); x.add_argument("--manifest",type=Path,required=True); x.set_defaults(func=prepare)
    x = sub.add_parser("run"); x.add_argument("--manifest",type=Path,required=True); x.add_argument("--workers",type=int,choices=range(1,7),default=1); x.set_defaults(func=run)
    x = sub.add_parser("launch"); x.add_argument("--manifest",type=Path,required=True); x.add_argument("--session",default="openface-pilot"); x.add_argument("--log",type=Path,required=True); x.add_argument("--workers",type=int,choices=range(1,7),default=1); x.set_defaults(func=launch)
    x = sub.add_parser("report"); x.add_argument("--manifest",type=Path,required=True); x.set_defaults(func=report)
    return p


if __name__ == "__main__":
    a = parser().parse_args(); a.func(a)
