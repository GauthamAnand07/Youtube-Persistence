#!/usr/bin/env python3
import csv, json, os, re, shutil, subprocess, tempfile, time
from pathlib import Path

ROOT=Path('/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads')
CENTRAL=Path('/mnt/storage/data/75hard/openpose_batch')
BIN=Path('/mnt/storage/data/75hard/tools/OpenPose/build/examples/openpose/openpose.bin')
MODEL=Path('/mnt/storage/data/75hard/tools/OpenPose/models')
DEPS=Path('/mnt/storage/data/75hard/tools/openpose-system-deps')
BUILD=Path('/mnt/storage/data/75hard/tools/OpenPose/build')
NAMES=['Nose','Neck','RShoulder','RElbow','RWrist','LShoulder','LElbow','LWrist','MidHip','RHip','RKnee','RAnkle','LHip','LKnee','LAnkle','REye','LEye','REar','LEar','LBigToe','LSmallToe','LHeel','RBigToe','RSmallToe','RHeel']
CENTRAL.mkdir(parents=True,exist_ok=True)
env=os.environ.copy(); env['LD_LIBRARY_PATH']=f'{DEPS}/usr/lib/x86_64-linux-gnu:{BUILD}/caffe/src/openpose_lib-build/install/lib:{BUILD}/caffe/src/openpose_lib-build/lib:/usr/lib/x86_64-linux-gnu'

def yid(p):
 m=re.search(r'\[([A-Za-z0-9_-]{6,})\]$',p.stem); return m.group(1) if m else p.stem
SHARD=int(os.environ.get('SHARD_INDEX','0')); SHARDS=int(os.environ.get('SHARD_TOTAL','1'))
items=[]
for ch in sorted(p for p in ROOT.iterdir() if p.is_dir()):
 vids=sorted((ch/'videos').glob('*.mp4')) if (ch/'videos').is_dir() else []
 for video in vids: items.append((ch,video))
items=items[SHARD::SHARDS]
manifest={'created':time.time(),'sample_seconds':10,'items':[{'channel':c.name,'video':str(v),'youtube_id':yid(v)} for c,v in items]}
(CENTRAL/f'full_dataset_shard_{SHARD}.json').write_text(json.dumps(manifest,indent=2))
results=[]
for ch,video in items:
 vid=yid(video); base=ch/'features'/'openpose'; raw=base/'json'/vid; csvdir=base/'csv'; summ=base/'summary'; stat=base/'status'
 for d in (raw,csvdir,summ,stat): d.mkdir(parents=True,exist_ok=True)
 sf=stat/f'{vid}.json'
 if sf.exists() and json.loads(sf.read_text()).get('state')=='complete': print('SKIP',vid,flush=True); continue
 sf.write_text(json.dumps({'state':'running','video':str(video),'started':time.time()},indent=2)); print('START',vid,ch.name,flush=True)
 tmp=Path(tempfile.mkdtemp(prefix='openpose_frames_'))
 try:
  subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(video),'-vf','fps=1/10',str(tmp/'%012d.jpg')],check=True)
  subprocess.run([str(BIN),'--image_dir',str(tmp),'--model_folder',str(MODEL)+'/','--display','0','--render_pose','0','--write_json',str(raw)],check=True,env=env)
  rows=[]; frame_files=sorted(raw.glob('*_keypoints.json'))
  for fi,jf in enumerate(frame_files):
   data=json.loads(jf.read_text()); people=data.get('people',[])
   for pi,p in enumerate(people):
    vals=p.get('pose_keypoints_2d',[]); row={'frame_index':fi,'timestamp_seconds':fi*10,'person_index':pi}
    conf=[]
    for k,n in enumerate(NAMES):
     x,y,c=(vals[k*3:k*3+3]+[0,0,0])[:3]; row[f'{n}_x']=x; row[f'{n}_y']=y; row[f'{n}_confidence']=c
     if c>0: conf.append(c)
    row['detected_keypoints']=len(conf); row['mean_confidence']=sum(conf)/len(conf) if conf else 0; rows.append(row)
  fields=['frame_index','timestamp_seconds','person_index']+[f'{n}_{s}' for n in NAMES for s in ('x','y','confidence')]+['detected_keypoints','mean_confidence']
  with (csvdir/f'{vid}.csv').open('w',newline='') as f:
   w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
  detected_frames=len({r['frame_index'] for r in rows}); summary={'state':'complete','youtube_id':vid,'channel':ch.name,'video':str(video),'sample_seconds':10,'sampled_frames':len(frame_files),'frames_with_people':detected_frames,'detection_rate':detected_frames/len(frame_files) if frame_files else 0,'person_rows':len(rows),'mean_confidence':sum(r['mean_confidence'] for r in rows)/len(rows) if rows else 0,'completed':time.time()}
  (summ/f'{vid}.json').write_text(json.dumps(summary,indent=2)); sf.write_text(json.dumps(summary,indent=2)); results.append(summary); print('DONE',vid,len(frame_files),len(rows),flush=True)
 except Exception as e:
  err={'state':'failed','youtube_id':vid,'video':str(video),'error':repr(e),'failed':time.time()}; sf.write_text(json.dumps(err,indent=2)); results.append(err); print('FAILED',vid,repr(e),flush=True)
 finally: shutil.rmtree(tmp,ignore_errors=True)
(CENTRAL/f'full_dataset_summary_shard_{SHARD}.json').write_text(json.dumps({'items':results,'complete':sum(x.get('state')=='complete' for x in results),'failed':sum(x.get('state')=='failed' for x in results)},indent=2))
print('FULL_SHARD_FINISHED',flush=True)
