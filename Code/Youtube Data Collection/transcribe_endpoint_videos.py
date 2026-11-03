#!/usr/bin/env python3
from pathlib import Path
import re
from faster_whisper import WhisperModel
ROOT=Path("/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads")
EXT={".srt",".vtt",".ass",".lrc",".sbv",".ttml"}; ID=re.compile(r"\[([A-Za-z0-9_-]{11})\]")
def stamp(x):
 ms=round(x*1000); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000); return f"{h:02}:{m:02}:{s:02},{ms:03}"
def usable(c,vid): return any(p.stat().st_size>0 and vid in p.name for p in (c/"subtitles").glob("*") if p.suffix.lower() in EXT)
vs=[]
for v in sorted(ROOT.glob("*/videos/*.mp4")):
 ids=ID.findall(v.name)
 if ids and not usable(v.parent.parent,ids[-1]): vs.append(v)
print(f"MISSING {len(vs)}",flush=True)
model=WhisperModel("small.en",device="cuda",compute_type="float32")
for n,v in enumerate(vs,1):
 out=v.parent.parent/"subtitles"/(v.stem+".local-whisper.srt"); txt=out.with_suffix(".txt")
 if out.exists() and out.stat().st_size: continue
 print(f"START {n}/{len(vs)} {v}",flush=True)
 segs,_=model.transcribe(str(v),language="en",vad_filter=True,beam_size=5); segs=list(segs); out.parent.mkdir(parents=True,exist_ok=True)
 out.write_text("".join(f"{i}\n{stamp(s.start)} --> {stamp(s.end)}\n{s.text.strip()}\n\n" for i,s in enumerate(segs,1)),encoding="utf-8")
 txt.write_text("\n".join(s.text.strip() for s in segs),encoding="utf-8")
 print(f"DONE {n}/{len(vs)} segments={len(segs)}",flush=True)
print("ALL_DONE",flush=True)
