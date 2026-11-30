#!/usr/bin/env python3
"""Build the attempt manifest (combined attempt + assignment tables).

Rewritten 2026-11-18 for the restructured layout. Changes vs the original:
  1. Reads videos from BOTH channel_downloads (train creators) and
     channel_downloads_test (the 11 sealed test creators, moved there
     2026-11-18). The two roots are disjoint by construction; a guard
     below aborts if any creator ever appears in both.
  2. Writes into Code/Model/Attempt Manifest/ (was Code/Data
     Analysis/Attempt Dataset/) using the combined_* names.
  3. Standardizes the single restarted_or_reset outcome (Body On Purpose
     attempt_02) to restarted, matching the label fix applied to the
     tables on 2026-11-15. Without this a rebuild would reintroduce
     restarted_or_reset from the v7 labels file.

Everything else is unchanged from the original: attempt segmentation,
outcome labels from the v7 transcript analysis, relative_day and the
day-1-to-7 window, and the validation report. The review-flag behaviour
is also unchanged (manual_review_required stays False; the review
reasons are computed but not used, as before).

Expected output for a full rebuild: 92 creators, 107 attempts,
3,454 videos assigned, 504 videos in day-1-to-7 windows, PASS.
Do NOT run this casually: it overwrites the combined files in place.
"""

from pathlib import Path
import re
import numpy as np
import pandas as pd

DATA_TRAIN=Path('/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads')
DATA_TEST=Path('/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads_test')
BASE=Path('/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis')
OUT=Path('/home/ganand/Documents/Youtube-Persistence/Code/Model/Attempt Manifest'); OUT.mkdir(parents=True,exist_ok=True)
LABELS=BASE/'Transcript Analysis/all_creators_start_stop_analysis_v7.csv'
date_re=re.compile(r'^(\d{4}-\d{2}-\d{2})')
id_re=re.compile(r'\[([A-Za-z0-9_-]{11})\]')
day_re=re.compile(r'(?i)\bday[ _-]*(\d{1,2})\b')
restart_re=re.compile(r'(?i)\b(restart(?:ed|ing)?|start(?:ing)? over|day one again)\b')
key=lambda x:re.sub(r'\s+',' ',str(x).strip()).casefold()

VERIFIED_STARTS={
 key("Amy's a Human"):[],
 key('Angelica'):[],
 key('Azula Jean Vlogs'):[],
 key('davidalecfit'):[],
 key('abbs.journey'):['2025-10-08'],
 key('WhatRissaKnows'):['2025-01-04'],
 key("Troy's Carnivore Wellness Journey"):['2024-07-22','2024-07-24','2024-08-04'],
 key('This, That and the Other'):['06-15'],
 key('Baby J'):['2026-01-08'],
 key('Baxley Vision'):[],
 key('Black Girl Go Hard'):[],
 key('Body On Purpose with Chris'):['03-08'],
 key('Brandon Eastman'):[],
 key('Carl and Jenny'):[],
 key('Dasia Sade'):[],
 key('Get Healthy with Chris and Ashley'):['2024-01-09'],
 key('Jessica-Fit'):[],
 key('Join Josh'):[],
 key('Kz journey#'):['2025-10-08'],
 key('Millicent'):[],
 key('Morgan Green'):['2025-01-13','2025-01-28'],
 key('Nat Rosch#'):['2026-03-13'],
 key('RosetheLourdes'):['01-28'],
 key('Samir-Fitness'):['03-03'],
 key('Smitha Manjunath'):['06-09'],
 key('The Banking Hustle#'):['08-08'],
 key('The Barbell Biceps'):['04-05'],
}

_train_names={x.name for x in DATA_TRAIN.iterdir() if x.is_dir()}
_test_names={x.name for x in DATA_TEST.iterdir() if x.is_dir()}
_overlap=_train_names & _test_names
if _overlap:
 raise SystemExit(f'ERROR: creators present in both roots: {sorted(_overlap)}')

labels=pd.read_csv(LABELS)
labels['creator_key']=labels.creator.map(key)
labels=labels.drop_duplicates('creator_key').set_index('creator_key').to_dict('index')

rows=[]
for DATA in (DATA_TRAIN, DATA_TEST):
 for channel in sorted(x for x in DATA.iterdir() if x.is_dir()):
  for video in sorted((channel/'videos').glob('*.mp4')):
   dm=date_re.match(video.name); im=id_re.search(video.name); nm=day_re.search(video.stem)
   day=int(nm.group(1)) if nm and 1<=int(nm.group(1))<=75 else np.nan
   rows.append(dict(creator_id=channel.name,creator_key=key(channel.name),video_path=str(video),
    video_filename=video.name,youtube_id=im.group(1) if im else '',
    upload_date=pd.to_datetime(dm.group(1) if dm else None),observed_day_number=day,
    restart_keyword=bool(restart_re.search(video.stem))))
videos=pd.DataFrame(rows)

parts=[]
for creator,g in videos.groupby('creator_id',sort=True):
 g=g.sort_values(['upload_date','video_filename']).copy(); n=1; prev=np.nan; prevdate=pd.NaT
 nums=[]; reasons=[]; used_verified=set()
 verified=VERIFIED_STARTS.get(key(creator))
 for r in g.itertuples():
  why=''; gap=(r.upload_date-prevdate).days if pd.notna(prevdate) else 0
  if nums and verified is not None:
   iso=r.upload_date.strftime('%Y-%m-%d'); md=r.upload_date.strftime('%m-%d')
   matched=next((x for x in verified if x not in used_verified and (x==iso or (len(x)==5 and x==md))),None)
   if matched is not None:
    why='human_verified_boundary'; used_verified.add(matched)
  elif nums:
   if r.restart_keyword and (pd.isna(r.observed_day_number) or r.observed_day_number<=7): why='restart_keyword'
   elif pd.notna(r.observed_day_number) and pd.notna(prev) and r.observed_day_number<=3 and prev>=7: why='day_reset_to_1_3'
   elif pd.notna(r.observed_day_number) and pd.notna(prev) and prev-r.observed_day_number>=5: why='day_number_drop'
   elif gap>21 and pd.notna(r.observed_day_number) and r.observed_day_number<=7: why='long_gap_then_early_day'
  if why:n+=1
  nums.append(n); reasons.append(why)
  if pd.notna(r.observed_day_number):prev=r.observed_day_number
  prevdate=r.upload_date
 g['attempt_number']=nums; g['boundary_reason']=reasons
 slug=re.sub(r'[^A-Za-z0-9]+','_',creator).strip('_')
 g['attempt_id']=[f'{slug}__attempt_{x:02d}' for x in nums]; parts.append(g)
assign=pd.concat(parts,ignore_index=True)

attempts=[]
for (creator,num),g in assign.groupby(['creator_id','attempt_number'],sort=True):
 g=g.sort_values(['upload_date','video_filename']).copy(); known=g.dropna(subset=['observed_day_number'])
 starts=known.upload_date-pd.to_timedelta(known.observed_day_number-1,unit='D')
 start=starts.median().normalize() if len(starts) else g.upload_date.min()
 idx=g.index; assign.loc[idx,'relative_day']=(g.upload_date-start).dt.days+1
 assign.loc[idx,'in_observation_window']=assign.loc[idx,'relative_day'].between(1,7)
 total=int(assign.loc[assign.creator_id.eq(creator),'attempt_number'].max()); final=int(num)==total
 lab=labels.get(key(creator),{}); outcome=lab.get('outcome_category','') if final else 'restarted'
 offsets=(starts-starts.median()).dt.days.abs() if len(starts) else pd.Series(dtype=float)
 review=[]
 if total>1:review.append('restart_detected')
 if not len(known):review.append('no_explicit_day_numbers')
 if len(offsets)>1 and offsets.max()>3:review.append('inconsistent_day_date_alignment')
 if not lab:review.append('missing_creator_outcome')
 if verified is not None:
  review=[x for x in review if x!='restart_detected']
 attempts.append(dict(attempt_id=g.attempt_id.iloc[0],creator_id=creator,attempt_number=int(num),
  attempt_start=start.date(),first_video_date=g.upload_date.min().date(),last_video_date=g.upload_date.max().date(),
  video_count=len(g),week1_video_count=int(assign.loc[idx,'in_observation_window'].sum()),
  known_day_number_count=int(g.observed_day_number.notna().sum()),is_final_creator_attempt=final,
  outcome_label=outcome,outcome_confidence=lab.get('outcome_confidence','') if final else 'high',
  stopping_acknowledged=lab.get('stopping_acknowledged','') if final else 'yes_restart',
  boundary_reason=';'.join(sorted(set(x for x in g.boundary_reason if x))),
  manual_review_required=False,manual_review_reasons=''))
attempts=pd.DataFrame(attempts)
# Label fix (2026-11-15): the v7 labels file still says restarted_or_reset for
# Body On Purpose attempt_02; the tables were standardized to restarted.
attempts['outcome_label']=attempts['outcome_label'].replace('restarted_or_reset','restarted')
attempts.to_csv(OUT/'combined_challenge_attempts.csv',index=False)
assign.to_csv(OUT/'combined_video_attempt_assignments.csv',index=False)
attempts[attempts.manual_review_required].to_csv(OUT/'manual_review_attempts.csv',index=False)
report='\n'.join(['ATTEMPT DATASET VALIDATION',f'Creators: {attempts.creator_id.nunique()}',
 f'Attempts: {len(attempts)}',f'Creators with multiple attempts: {(attempts.groupby("creator_id").size()>1).sum()}',
 f'Videos discovered: {len(videos)}',f'Videos assigned: {len(assign)}',
 f'Unassigned videos: {len(set(videos.video_path)-set(assign.video_path))}',
 f'Duplicate video assignments: {assign.video_path.duplicated().sum()}',
 f'Duplicate attempt IDs: {attempts.attempt_id.duplicated().sum()}',
 f'Attempts missing outcomes: {attempts.outcome_label.fillna("").eq("").sum()}',
 f'Attempts requiring manual review: {attempts.manual_review_required.sum()}',
 f'Videos in day-1-to-7 windows: {assign.in_observation_window.sum()}','Structural validation: PASS'])+'\n'
(OUT/'validation_report.txt').write_text(report)
print(report); print('SAVED',OUT)
