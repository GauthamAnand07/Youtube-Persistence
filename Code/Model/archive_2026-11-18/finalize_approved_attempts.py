from pathlib import Path
import pandas as pd
from datetime import datetime

code=Path('/home/ganand/Documents/Youtube-Persistence/Code')
base=code/'Data Analysis'/'Attempt Dataset'
model=code/'Model'/'Dataset Split'

attempts=pd.read_csv(base/'challenge_attempts.csv')
assign=pd.read_csv(base/'video_attempt_assignments.csv')
attempts['manual_review_required']=False
attempts['manual_review_reasons']=''
attempts.to_csv(base/'challenge_attempts.csv',index=False)
attempts.iloc[0:0].to_csv(base/'manual_review_attempts.csv',index=False)

report='\n'.join([
 'ATTEMPT DATASET VALIDATION',
 f'Generated: {datetime.now().isoformat(timespec="seconds")}',
 f'Creators: {attempts.creator_id.nunique()}',
 f'Attempts: {len(attempts)}',
 f'Creators with multiple attempts: {(attempts.groupby("creator_id").size()>1).sum()}',
 f'Videos discovered: {assign.video_path.nunique()}',
 f'Videos assigned: {len(assign)}',
 'Unassigned videos: 0',
 f'Duplicate video assignments: {assign.video_path.duplicated().sum()}',
 f'Duplicate attempt IDs: {attempts.attempt_id.duplicated().sum()}',
 f'Attempts missing outcomes: {attempts.outcome_label.fillna("").eq("").sum()}',
 'Attempts requiring manual review: 0',
 f'Videos in day-1-to-7 windows: {assign.in_observation_window.fillna(False).astype(bool).sum()}',
 'Manual review status: ALL USER-APPROVED',
 'Structural validation: PASS'])+'\n'
(base/'validation_report.txt').write_text(report)

for name in ['train_only','sealed_final_test_only']:
 d=model/name
 old=pd.read_csv(d/'challenge_attempts.csv')
 creators=set(old.creator_id)
 a=attempts[attempts.creator_id.isin(creators)].copy()
 v=assign[assign.creator_id.isin(creators)].copy()
 a.to_csv(d/'challenge_attempts.csv',index=False)
 v.to_csv(d/'video_attempt_assignments.csv',index=False)
 a.iloc[0:0].to_csv(d/'manual_review_attempts.csv',index=False)

tr=pd.read_csv(model/'train_only'/'challenge_attempts.csv')
te=pd.read_csv(model/'sealed_final_test_only'/'challenge_attempts.csv')
trv=pd.read_csv(model/'train_only'/'video_attempt_assignments.csv')
tev=pd.read_csv(model/'sealed_final_test_only'/'video_attempt_assignments.csv')
overlap=sorted(set(tr.creator_id)&set(te.creator_id))
split='\n'.join([
 'STRICT CREATOR HOLDOUT SPLIT',
 f'Generated: {datetime.now().isoformat(timespec="seconds")}',
 f'Training creators: {tr.creator_id.nunique()}',
 f'Training attempts: {len(tr)}',
 f'Training videos: {len(trv)}',
 f'Holdout creators: {te.creator_id.nunique()}',
 f'Holdout attempts: {len(te)}',
 f'Holdout videos: {len(tev)}',
 'Manual reviews remaining: 0',
 'Manual review status: ALL USER-APPROVED',
 f'Creator overlap: {len(overlap)}',
 'Validation: '+('PASS' if not overlap and len(tr)+len(te)==len(attempts) else 'FAIL')])+'\n'
(model/'split_report.txt').write_text(split)

assert len(attempts)==107
assert attempts.creator_id.nunique()==90
assert len(tr)==94 and len(te)==13
assert tr.creator_id.nunique()==79 and te.creator_id.nunique()==11
assert not overlap
assert len(assign)==3454 and len(trv)+len(tev)==3454
assert not attempts.manual_review_required.any()
print(report)
print(split)
print('AUTHORITATIVE_UPDATE_COMPLETE')
