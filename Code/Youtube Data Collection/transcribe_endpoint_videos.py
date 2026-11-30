#!/usr/bin/env python3
from pathlib import Path
import re
from faster_whisper import WhisperModel

ROOT = Path('/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads')
EXT = {'.srt', '.vtt', '.ass', '.lrc', '.sbv', '.ttml'}
ID = re.compile(r'\[([A-Za-z0-9_-]{11})\]')
TIMING = re.compile(r'^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}[,.]\d{3}\s*-->')
HEADER = re.compile(r'^\s*(?:WEBVTT|NOTE.*|STYLE|REGION|\d+)\s*$', re.I)
TAGS = re.compile(r'<[^>]+>|\{[^}]+\}')

def stamp(seconds):
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def has_caption_text(path):
    try:
        raw = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False
    text = ' '.join(TAGS.sub('', line).strip() for line in raw.splitlines() if line.strip() and not TIMING.match(line) and not HEADER.match(line))
    return bool(text.strip())

def usable(channel, video_id):
    folder = channel / 'subtitles'
    return folder.is_dir() and any(video_id in path.name and path.suffix.lower() in EXT and has_caption_text(path) for path in folder.glob('*') if path.is_file())

videos = []
for video in sorted(ROOT.glob('*/videos/*.mp4')):
    matches = ID.findall(video.name)
    if matches and not usable(video.parent.parent, matches[-1]):
        videos.append(video)

print(f'MISSING {len(videos)}', flush=True)
model = WhisperModel('small.en', device='cuda', compute_type='float32')
for index, video in enumerate(videos, 1):
    output = video.parent.parent / 'subtitles' / (video.stem + '.local-whisper.srt')
    text_output = output.with_suffix('.txt')
    if output.exists() and has_caption_text(output):
        continue
    print(f'START {index}/{len(videos)} {video}', flush=True)
    segments, _ = model.transcribe(str(video), language='en', vad_filter=True, beam_size=5)
    segments = list(segments)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(''.join(f'{i}\n{stamp(segment.start)} --> {stamp(segment.end)}\n{segment.text.strip()}\n\n' for i, segment in enumerate(segments, 1)), encoding='utf-8')
    text_output.write_text('\n'.join(segment.text.strip() for segment in segments), encoding='utf-8')
    print(f'DONE {index}/{len(videos)} segments={len(segments)}', flush=True)
print('ALL_DONE', flush=True)
