from pathlib import Path
import csv, random
import numpy as np
import pandas as pd

ROOT=Path("/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads")
OUT=Path("/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/OpenFace Feature Variance")
OUT.mkdir(parents=True,exist_ok=True)
EXCLUDE={"frame","face_id","timestamp","confidence","success"}
creators=[]
for d in ROOT.iterdir():
    files=list((d/"features"/"openface").glob("*.csv"))
    if files: creators.append((d,files))
random.seed(7505)
selected=random.sample(sorted(creators,key=lambda x:x[0].name),5)
rows=[]; pooled=[]
for creator,files in selected:
    parts=[]
    for f in files:
        try:
            q=pd.read_csv(f)
            q.columns=q.columns.str.strip()
            q=q.apply(pd.to_numeric,errors="coerce")
            q=q.loc[q.get("success",pd.Series(1,index=q.index)).fillna(0)>0]
            q["__video__"]=f.stem
            parts.append(q)
        except Exception as e: print("SKIP",f,e)
    if not parts: continue
    d=pd.concat(parts,ignore_index=True,sort=False)
    numeric=[c for c in d.columns if c!="__video__" and c not in EXCLUDE and pd.api.types.is_numeric_dtype(d[c])]
    for feature in numeric:
        x=d[feature].dropna()
        if len(x)<2: continue
        rows.append({"creator":creator.name,"feature":feature,"variance":x.var(ddof=1),"std":x.std(ddof=1),"mean":x.mean(),"n":len(x),"videos":d["__video__"].nunique()})
    pooled.append(d.assign(creator=creator.name))
per=pd.DataFrame(rows)
all_data=pd.concat(pooled,ignore_index=True,sort=False)
summary=per.groupby("feature").agg(mean_creator_variance=("variance","mean"),median_creator_variance=("variance","median"),creators=("creator","nunique"),total_observations=("n","sum")).reset_index()
summary["feature_group"]=np.select([summary.feature.str.startswith("AU"),summary.feature.str.match(r"[XYZ]_[0-9]+"),summary.feature.str.match(r"[xy]_[0-9]+"),summary.feature.str.startswith("pose_"),summary.feature.str.startswith("gaze_")],["action_unit","3d_landmark","2d_landmark","head_pose","gaze"],default="model_parameter")
summary["rank_within_group"]=summary.groupby("feature_group")["median_creator_variance"].rank(ascending=False,method="dense")
summary=summary.sort_values(["feature_group","rank_within_group"])
per.to_csv(OUT/"per_creator_feature_variance.csv",index=False)
summary.to_csv(OUT/"feature_variance_summary.csv",index=False)
pd.DataFrame({"creator":[x[0].name for x in selected],"csv_files":[len(x[1]) for x in selected]}).to_csv(OUT/"sampled_creators.csv",index=False)
top=summary[summary.rank_within_group<=10]
top.to_csv(OUT/"top_10_features_per_group.csv",index=False)
with open(OUT/"snapshot_summary.txt","w") as f:
    f.write("Random seed: 7505\nCreators: "+", ".join(x[0].name for x in selected)+"\n\n")
    for g,q in top.groupby("feature_group"):
        f.write(g.upper()+"\n"+q[["feature","median_creator_variance","mean_creator_variance","creators"]].to_string(index=False)+"\n\n")
print("CREATORS",[x[0].name for x in selected]);print("FEATURES",len(summary));print(top.groupby("feature_group").head(5).to_string(index=False));print("SAVED",OUT)
