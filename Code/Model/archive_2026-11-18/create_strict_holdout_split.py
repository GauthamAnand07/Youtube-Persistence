from pathlib import Path
from datetime import datetime
import shutil
import pandas as pd
base=Path("/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/Attempt Dataset")
stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
backup=base.parent/f"Attempt Dataset Backup {stamp}"
shutil.copytree(base,backup)
holdout=["The Runner's High","What Rissa Knows","Andrew Ipe","Kiran desi fitness","KD Diaries","Aiden Escobedo","WeOneFam","Disciplined Faith","Andrew Kim M.D.","NENES MUNCHIES","HOLY FIT"]
def norm(x):
 return "".join(ch for ch in str(x).strip().casefold() if ch.isalnum())
attempts=pd.read_csv(base/"challenge_attempts.csv")
videos=pd.read_csv(base/"video_attempt_assignments.csv")
manual=pd.read_csv(base/"manual_review_attempts.csv")
actual={norm(x):x for x in attempts.creator_id.dropna().unique()}
matched={norm(x):actual[norm(x)] for x in holdout if norm(x) in actual}
unmatched=[x for x in holdout if norm(x) not in actual]
keys=set(matched)
out=base.parents[1]/"Model"/"Dataset Split"
train=out/"train_only"
test=out/"sealed_final_test_only"
train.mkdir(parents=True,exist_ok=True)
test.mkdir(parents=True,exist_ok=True)
for df,name in [(attempts,"challenge_attempts.csv"),(videos,"video_attempt_assignments.csv"),(manual,"manual_review_attempts.csv")]:
 mask=df.creator_id.map(norm).isin(keys)
 df.loc[~mask].to_csv(train/name,index=False)
 df.loc[mask].to_csv(test/name,index=False)
(train/"DO_NOT_INCLUDE_TEST_CREATORS.txt").write_text("These files exclude all sealed final-test creators. Do not merge sealed_final_test_only into training.\n")
(test/"HOLDOUT_CREATORS.txt").write_text("\n".join(holdout)+"\n")
train_attempts=pd.read_csv(train/"challenge_attempts.csv")
test_attempts=pd.read_csv(test/"challenge_attempts.csv")
overlap=set(train_attempts.creator_id.map(norm)) & set(test_attempts.creator_id.map(norm))
report="\n".join([f"Backup: {backup}",f"Requested holdout creators: {len(holdout)}",f"Matched holdout creators: {len(matched)}",f"Unmatched names: {unmatched}",f"Training creators: {train_attempts.creator_id.nunique()}",f"Training attempts: {len(train_attempts)}",f"Test creators: {test_attempts.creator_id.nunique()}",f"Test attempts: {len(test_attempts)}",f"Creator overlap: {len(overlap)}",f"Validation: {'PASS' if not overlap and not unmatched else 'REVIEW'}"])
(out/"split_report.txt").write_text(report+"\n")
(base/"create_strict_holdout_split.py").write_text(Path(__file__).read_text() if '__file__' in globals() else '')
print(report)
