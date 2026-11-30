from pathlib import Path
import json, re
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, pearsonr

DATA = Path("/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads")
OUT = Path("/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/Video Length Correlation")
OUT.mkdir(parents=True, exist_ok=True)
patterns=[re.compile(r"\bday\s*#?\s*(\d{1,3})\b",re.I),re.compile(r"\b(\d{1,3})\s*(?:/|of)\s*75\b",re.I)]
def day(t):
    for p in patterns:
        m=p.search(str(t or ""))
        if m and 1<=int(m.group(1))<=100:return int(m.group(1))
    return np.nan
rows=[]
for creator in sorted(DATA.iterdir()):
    md=creator/"metadata"
    if not md.is_dir():continue
    seen=set()
    for f in md.glob("*.info.json"):
        try:
            d=json.loads(f.read_text(errors="ignore")); vid=d.get("id"); dur=d.get("duration")
            if not vid or vid in seen or not isinstance(dur,(int,float)) or dur<=0:continue
            seen.add(vid); rows.append({"creator":creator.name,"video_id":vid,"minutes":dur/60,"day":day(d.get("title"))})
        except (OSError,json.JSONDecodeError):pass
v=pd.DataFrame(rows); c=v.dropna(subset=["day"]).copy(); c["day"]=c.day.astype(int)
a=v.groupby("creator").agg(total_video_count=("video_id","nunique"),mean_length_minutes=("minutes","mean"),median_length_minutes=("minutes","median")).reset_index()
b=c.groupby("creator").agg(challenge_video_count=("video_id","nunique"),challenge_mean_length=("minutes","mean"),challenge_median_length=("minutes","median"),maximum_observed_day=("day","max")).reset_index()
e=c[c.day.between(1,10)].groupby("creator").agg(early_video_count=("video_id","nunique"),early_mean_length=("minutes","mean"),early_median_length=("minutes","median")).reset_index()
s=a.merge(b,on="creator",how="left").merge(e,on="creator",how="left"); s.to_csv(OUT/"creator_video_length_posting_summary.csv",index=False)
def corr(df,x,y,label,min_y=3):
    q=df[[x,y]].dropna(); q=q[q[y]>=min_y]; sr,sp=spearmanr(q[x],q[y]); pr,pp=pearsonr(q[x],q[y]); return {"analysis":label,"n":len(q),"spearman_rho":sr,"spearman_p":sp,"pearson_r":pr,"pearson_p":pp}
e3 = s[s["early_video_count"] >= 3].copy()
r=pd.DataFrame([
 corr(s,"mean_length_minutes","total_video_count","All videos: mean length vs count"),
 corr(s,"median_length_minutes","total_video_count","All videos: median length vs count"),
 corr(s,"challenge_mean_length","challenge_video_count","Challenge videos: mean length vs count"),
 corr(s,"challenge_median_length","challenge_video_count","Challenge videos: median length vs count"),
 corr(e3,"early_mean_length","challenge_video_count","Days 1-10 mean length vs eventual count",0),
 corr(e3,"early_median_length","challenge_video_count","Days 1-10 median length vs eventual count",0),
 corr(e3,"early_mean_length","maximum_observed_day","Days 1-10 mean length vs maximum day",0)])
r.to_csv(OUT/"correlation_results.csv",index=False)
r.to_csv(OUT / "correlation_results.csv", index=False)

lines = [
    "VIDEO LENGTH VS POSTING VOLUME",
    f"Videos: {len(v):,}; creators: {v.creator.nunique():,}",
    f"Challenge videos: {len(c):,}; creators: {c.creator.nunique():,}",
    "",
]

for x in r.itertuples():
    lines.append(
        f"{x.analysis}: n={x.n}, "
        f"Spearman rho={x.spearman_rho:.3f}, p={x.spearman_p:.4g}; "
        f"Pearson r={x.pearson_r:.3f}, p={x.pearson_p:.4g}"
    )

lines += [
    "",
    "Spearman is primary because counts and durations are skewed.",
    "Correlation is not causation.",
    "Whole-period averages are retrospective; Days 1-10 is the cleaner predictive check.",
    "No stored test/train flag was found, so this is exploratory rather than held-out validation.",
]

(OUT / "analysis_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
print("SAVED", OUT)
