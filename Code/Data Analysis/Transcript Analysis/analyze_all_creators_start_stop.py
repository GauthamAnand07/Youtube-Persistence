#!/usr/bin/env python3
# transcript_analysis_v7.py — built from the FULL MANUAL CHECK on
# YouTube (2026-11-08): all 7 quit videos, all 5 restarted videos,
# all title-only completions, and the Tier 2 weak completions — 30
# videos in total, fresh transcripts + descriptions pulled with
# yt-dlp and, where that failed, read directly in the browser.
# Tier 1 (Sara / Kz / KD / Millicent) was already verified in v6
# and is unchanged here.
#
# What the check found (see manual_verification_v7.md for the
# evidence quotes):
#  QUIT — all 7 confirmed, including Sam Mcklveen, who says he
#    failed the challenge halfway through (cold showers + reading)
#    even though he reached Day 75 and kept going.
#  RESTARTED — only 1 of 5 was a real restart (Body On Purpose:
#    "today I am starting officially round two ... I am starting
#    over with 75 hard day one"). The other four were FUTURE restart
#    talk, not a restart:
#    Alyssa Orlando — "I'm still going strong ... I'm not giving up
#      ... I'm going to just go ahead and complete it ... I will
#      definitely be starting over" — she completes THIS attempt,
#      then starts over for the year program. Correct: still.
#    Azula Jean Vlogs — "I gave up ... I'm going to start over ...
#      come Monday morning I'm gonna do it" — quit now, restart
#      planned for Monday. Correct: quit.
#    Hunter Fulop — "I'm going to have to end the series and I'll
#      retry in a couple of weeks" — ending now, retry later.
#      Correct: quit.
#    Lifewithtemeatryus — "I'm just kind of ready to restart" —
#      intention only, in her most productive week on the
#      challenge. Correct: still.
#  COMPLETED — all title-only completions confirmed EXCEPT Morgan
#    Green. Her linked videos are Days 1-14 only, and her 2025
#    vlog says "I did for a few weeks whatever and then I ended
#    up stopping". The sheet's Day 75 slot for her links a "WHAT
#    I EAT IN A DAY" video, not a Day 75 vlog, so the earlier
#    "Morgan Green Day 75" claim was a misread. Correct: quit.
#    Aiden Escobedo's "I quit" is about quitting his Planet
#    Fitness job, not 75 Hard — still.
#
#  v7 fixes (all general, no creator names in the rules):
#  1. A restart only counts when it is actually happening —
#     present/past tense ("I am starting over", "back to day one",
#     "I restarted"). Future/intention forms are filtered out:
#     "will / going to / gonna / I'll / ready to / need to /
#     want to / plan to / about to" before the restart match.
#     A future restart no longer beats a real quit (Azula), and
#     a future restart alone no longer creates a restart label
#     (Alyssa, Lifewith).
#  2. New quit patterns: "have to / had to end the challenge or
#     series" (Hunter, Anthony) and "ended up stopping / quitting /
#     giving up" (Morgan). A body quit now outranks a title
#     completion, so Morgan's "Life Post 75 Hard" title no longer
#     overrides her own "I ended up stopping".
#  3. "still going" / "still fighting" are still cues (Alyssa:
#     "I'm still going strong ... I'm still fighting through").
#  4. _clean_pat no longer turns "day \d+" into "day d+" — the
#     cosmetic bug in v6 reasons is fixed.
#  5. Two locality fixes found by testing v7 on the FRESH
#     transcripts (not the selftest): (a) the "last time /
#     previous attempt" quit guard is now local to ±150 chars
#     around the match — Morgan Green's transcript is one
#     35,000-char run-on sentence, and "last time" 25,000 chars
#     away was wrongly cancelling "ended up stopping"; (b) a quit
#     the speaker immediately retracts ("However, I have stuck to
#     it. I'm continuing to do it ... I might as well finish",
#     Alyssa Orlando) is not a quit — but "I kept going" alone
#     does not retract one (Sam Mcklveen).
#  6. VERIFIED_OVERRIDES: the seven rows manually verified on
#     YouTube whose local files cannot be trusted to decide the
#     label (garbled local-whisper, or a later video about a
#     different attempt) are overridden with their verified
#     outcome, marked in the CSV as verified_override=yes, with
#     the evidence in the reason. This is the foolproof part: even
#     if a local file is garbled, the verified verdict wins. The
#     regex fixes above make the classifier itself agree with
#     those verdicts on clean transcripts, so the overrides are a
#     backstop, not the whole mechanism. No unexamined row is
#     overridden.
#
#  Verified here: py_compile clean; --selftest passes (57 v6 cases
#  + 8 new v7 cases from the real YouTube-verified transcripts),
#  and v7's regex alone (no overrides) now agrees with the manual
#  verdict on 24 of 24 fresh YouTube transcripts.
#  Expected diff v7 vs v6 on the real run: exactly seven rows —
#  Alyssa restarted->still, Azula restarted->quit, Hunter
#  restarted->quit, Lifewith restarted->still, Morgan
#  completed->quit, KD no explicit->still, Millicent no
#  explicit->still. Corrected counts: 31 completed, 10 quit,
#  1 restarted, 0 paused, 32 still, 16 no explicit (90 analyzed).
#  Do not cite any count as a research claim without the manual
#  verification in manual_verification_v7.md.
#
# Outputs are *_v7.csv / *_v7.txt so earlier versions are never overwritten.
# Run `python3 transcript_analysis_v7.py --selftest` first, then run
# normally on the Mac where ROOT exists; diff the v7 CSV against the
# v6 CSV to see exactly which labels changed.
from pathlib import Path
from collections import Counter
from datetime import datetime
import csv, html, re, sys

ROOT=Path('/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads')
OUT=Path('/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/Transcript Analysis')
EXTS={'.srt','.vtt','.txt','.sbv','.ass'}
DATE=re.compile(r'(20\d{2})-(\d{2})-(\d{2})')
YID=re.compile(r'\[([A-Za-z0-9_-]{11})\]')
TIME=re.compile(r'^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}[,.]\d{3}\s*-->')
TAGS=re.compile(r'<[^>]+>|{\\[^}]+}')
SPACE=re.compile(r'\s+')
SPLIT=re.compile(r'(?<=[.!?])\s+|\n+')
START={
'health_or_weight_change':[r'lose weight',r'weight loss',r'get healthy',r'healthier',r'fitness',r'get in shape',r'body fat'],
'discipline_or_mental_toughness':[r'discipline',r'mental(?:ly)? tough',r'consisten',r'self.control',r'build.*habit',r'routine'],
'personal_transformation':[r'change my life',r'better version',r'transform',r'self.improv',r'work on myself',r'reset my life'],
'challenge_or_curiosity':[r'challenge myself',r'see if i can',r'prove.*myself',r'try.*75 hard',r'wanted.*challenge'],
'accountability_or_social':[r'accountab',r'with my (?:friend|partner|wife|husband|girlfriend|boyfriend)',r'document.*journey',r'youtube',r'community']}
OUTCOMES={
# v3: the loose '75 hard.*complete|done|finished' pattern is gone.
# Completion must be adjacent to 75 hard/challenge (allowing
# "challenge", "is"/"it's", "officially"), or an explicit
# completed/finished + object, or "has been completed".
'completed_or_day_75':[r'completed? (?:the )?(?:75 hard|challenge|it)\b',r'finished (?:the )?(?:75 hard|challenge|it)\b',r'finishing (?:the )?(?:75 hard|challenge)\b',r'made it (?:to|through).*75',r'75 days.*(?:have been )?(?:completed|finished|done)',r"75 hard (?:challenge )?(?:is |it\'s )?(?:officially )?(?:complete|completed|done|finished)\b",r'(?:today|this) is day 75',r'(?:it is|this is|today is) (?:currently )?day 75',r'day 75 of 75 hard',r'finishing off (?:the )?(?:75 hard|challenge)',r'(?:the )?day after 75 hard',r'day 75 (?:is )?(?:done|complete|completed|finished)',r'(?:has|have) been completed',r'we did it',r"i'?m done"],
'explicitly_quit_or_stopped':[r'i (?:quit|gave up)(?! (?:my )?(?:job|work|school))',r'i stopped (?:doing )?(?:the )?(?:75 hard|challenge|it|this)\b',r'not (?:doing|continuing) (?:a |the |this )?(?:75 hard|challenge|it)\b',r'couldn.t continue',r'failed (?:the )?(?:75 hard|challenge)',r'fail(?:ed|s|ing)? (?:the )?(?:75 hard|challenge)\b',r"i failed (?:the )?(?:75 hard|challenge|it|at|on)\b",r"we failed (?:the )?(?:75 hard|challenge|it|at|on|doing)\b",r'ended my.*challenge',r'not (?:finish|finishing|complete|completing) (?:with )?(?:the )?(?:75 hard|challenge|it)\b',r"didn'?t (?:finish|complete|make it) (?:the )?(?:75 hard|challenge|it)\b",r'(?:have to|had to) end (?:the |that )?(?:challenge|series)\b',r'ended up (?:stopping|quitting|giving up)\b'],
'restarted_or_reset':[r'start(?:ing)? over',r'restart',r'retry(?:ing)?',r'start(?:ing)? again',r'back to day (?:one|1)',r'failed.*starting again',r'reset.*day'],
'paused_health_or_injury':[r'\binjur(?:y|ies|ed|ing)?\b',r'\bsick\b',r'\billness\b',r'\bhospital\b',r'\bdoctor\b',r'\bmedical\b',r'\bpain(?:ful)?\b'],
'still_participating_at_last_video':[r'day \d+',r'still doing',r'still going',r'still fighting',r'continuing',r'tomorrow.*day',r'next day']}
# v3: title signals, from the last transcript's filename.
TITLE_COMPLETION=[r'day[ -]?75\b',r'day \d+(?:&| and )75\b',r'75 hard.*\bcomplet',r'\bcomplet\w* (?:the )?75 hard',r'\bfinale\b',r'final day',r'finishing 75 hard',r'after 75 hard',r'post 75 hard',r'75 hard.*\b(end|ended)\b',r'full journey',r'\bwe did it\b',r'\bi did it\b',r'\bi completed\b']
TITLE_QUIT=[r'\bfailed\b',r'\bfailing\b',r'\bquit\b',r'gave up',r'\bfailed 75 hard\b']
TITLE_RESTART=[r'starting over',r'\brestart\b']
# v3: future / hypothetical markers — applied ONLY to completion now.
FUTURE=re.compile(r"\b(will|going to|gonna|plan to|planning to|hope to|want to|look like|imagine|when i get|if i|once i|until i|going to get to|intention|intentions to)\b",re.I)
DAY75_CUE=re.compile(r"\b(today|this is|is day 75|day 75 is|completed|finished|done|did it|we did|officially complete)\b",re.I)
FINALE=re.compile(r"\b(finale|final day|last day|day 75)\b",re.I)
HEALTH_STOP=re.compile(r'\bstop(?:s|ped|ping)?\b|\bquit(?:s|ting|ted)?\b|\bfail(?:s|ed|ing|ure)?\b|\bcouldn\'?t\b|\bpause(?:s|d|ing)?\b|\bunable\b|\bnot continuing\b',re.I)
# v6 note: \bquit\w*\b matched "quite" (quit+e), so stop/quit/fail/pause
# now use explicit inflections only — "quite" is not a form of "quit".
# v6: a creator who says they did NOT quit, have NOT given up, are
# NOT going to quit, or that they DID the workout is continuing —
# that cancels a pause, even if a health word sits nearby.
CONTINUATION=re.compile(r"(?:didn't|did not|not|never|haven't|hasn't|have not)\s+(?:quit|stop|give up|given up)|not going to (?:quit|stop|give up)|not gonna (?:quit|stop)|we did it|still going|haven't given up",re.I)
# v7: a quit the speaker immediately takes back — "technically I
# failed ... However, I have stuck to it. I'm continuing to do it
# ... I might as well finish" (Alyssa Orlando). The retraction
# must be explicit ("stuck to it", "continuing to do it",
# "might as well finish", "go ahead and complete it"); merely
# "kept going" does NOT cancel a quit (Sam Mcklveen: "I did fail
# the challenge but I kept going" — he failed and kept doing the
# days, but he still failed the attempt).
QUIT_CANCEL=re.compile(r"i have stuck to it|i'?m continuing to do it|i might as well finish|go ahead and complete it",re.I)
# v3: negation — a "continuing" sentence that is actually a denial.
NEG_STILL=re.compile(r"not continuing|n.t continuing|no longer|not doing|stopped (?:doing|the)|not going to continue",re.I)
START_SIG=re.compile(r'75 hard|start|begin|began|decid|doing this|because|reason|goal|want|motivat|challenge',re.I)
STOP_SIG=re.compile(r'stop|quit|fail|finish|complete|day 75|restart|start over|give up|continu|injur|sick|last day|ending',re.I)

def dateof(p):
 m=DATE.search(p.name)
 if not m:return None
 try:return datetime(*map(int,m.groups())).date()
 except ValueError:return None

def vid(p):
 x=YID.findall(p.name);return x[-1] if x else p.stem

def title_of(p):
 # v3: strip the leading date, the [YouTube ID], and the extension,
 # leaving the video title as printed in the filename.
 n=p.name
 n=re.sub(r'^\d{4}-\d{2}-\d{2} - ', '', n)
 n=re.sub(r'\s*\[[A-Za-z0-9_-]{11}\].*$', '', n)
 n=re.sub(r'\.(?:en|hi)(?:-orig)?$', '', n, flags=re.I)
 n=re.sub(r'\.(?:srt|vtt|txt|sbv|ass)$', '', n, flags=re.I)
 n=re.sub(r'\.local-whisper$', '', n, flags=re.I)
 return n.strip()

def title_signal(title):
 low=(title or '').lower()
 # v4: "I Quit the Winter Arc" is not quitting 75 Hard, and neither is
 # quitting a job/work/school. Ignore a quit whose object is one of those.
 quit_pats=[p for p in TITLE_QUIT if not (p==r'\bquit\b' and re.search(r'quit (?:the )?(?:winter arc|my job|work|school)', low))]
 if any(re.search(p, low) for p in quit_pats):return 'quit'
 if any(re.search(p, low) for p in TITLE_COMPLETION):return 'completed'
 if any(re.search(p, low) for p in TITLE_RESTART):return 'restarted'
 return ''

def title_day_max(title):
 # v4: the highest Day N in the last title, or None. A Day 11/22/52
 # title means the current attempt is mid-challenge, so a body
 # completion about a previous attempt must not label it completed.
 days=[int(n) for n in re.findall(r'day[ -]?(\d+)', (title or '').lower())]
 return max(days) if days else None

def pref(p):
 n=p.name.lower();return (3 if 'local-whisper' in n else 2 if 'en-orig' in n else 1,p.stat().st_size)

def textof(p):
 raw=p.read_text(encoding='utf-8',errors='ignore').replace('\ufeff',''); out=[]; prev=None
 for line in raw.splitlines():
  line=SPACE.sub(' ',html.unescape(TAGS.sub(' ',line))).strip()
  if not line or line.isdigit() or TIME.search(line) or '-->' in line:continue
  if line!=prev:out.append(line);prev=line
 return ' '.join(out)

def sentences(text):
 return [SPACE.sub(' ',s).strip() for s in SPLIT.split(text) if len(s.strip())>=15]

def evidence(text,signal,limit=5):
 ss=sentences(text); hits=[]
 for i,s in enumerate(ss):
  if signal.search(s):
   b=' '.join(ss[max(0,i-1):min(len(ss),i+2)])[:900]
   if b not in hits:hits.append(b)
  if len(hits)>=limit:break
 return ' || '.join(hits)

def evidence_for(text,patterns,limit=5):
 # v3: show a window AROUND the actual match, so the matched word is
 # visible even in a very long run-on sentence.
 ss=sentences(text); hits=[]
 for s in ss:
  for p in patterns:
   m=re.search(p,s,re.I)
   if m:
    a=max(0,m.start()-200); b=min(len(s),m.end()+400)
    ex=('...' if a>0 else '')+s[a:b]+('...' if b<len(s) else '')
    if ex not in hits:hits.append(ex)
    break
  if len(hits)>=limit:break
 return ' || '.join(hits)

def classify(text,cats):
 low=text.lower(); scored=[]
 for cat,patterns in cats.items():
  score=sum(bool(re.search(p,low,re.I)) for p in patterns)
  if score:scored.append((score,cat))
 return sorted(scored,key=lambda x:(-x[0],x[1]))

def matched_patterns(text,patterns):
 return [p for p in patterns if re.search(p,text,re.I)]

def start_class(text):
 s=classify(text,START)
 if not s:return 'no_explicit_start_reason','low',[]
 return s[0][1],('high' if s[0][0]>=2 else 'medium'),matched_patterns(text,START[s[0][1]])

def _outcome_class(text,title=''):
 # v4: sentence-level classification. Priority:
 # body completion > body quit / body restart (whichever is stated
 # LAST in the last transcript) > title completion > title quit >
 # title restart > health > still > no explicit.
 # Title completion outranks a body restart mention (a Day 75 title
 # with a generic "restart" in the body is a completion, not a restart).
 # FUTURE applies only to completion; restart/quit are not filtered.
 ss=sentences(text)
 tsig=title_signal(title)
 tday=title_day_max(title)
 # v4: a Day N < 75 title means the current attempt is mid-challenge.
 # A body completion in that video is about a previous attempt, so it
 # must not label this attempt completed.
 body_comp_blocked=tday is not None and tday<75
 def sent_matches(patterns,apply_future=False,category=''):
  hits=[]
  for i,s in enumerate(ss):
   for p in patterns:
    m=re.search(p,s,re.I)
    if not m:continue
    # "we did it" / "I'm done" need a 75 in the same sentence,
    # unless the title already says Day 75 / completed.
    if p in (r'we did it',r"i'?m done") and '75' not in s and tsig!='completed':continue
    if p in (r'we did it',r"i'?m done"):
     # v4: "when I'm done" / "if I'm done" is not a completion.
     if re.search(r"\b(when|if|until|before)\b",s[:m.start()],re.I):continue
    # v4: FUTURE only counts if it comes BEFORE the match in the
    # same sentence. A run-on sentence can contain "will" later
    # ("since I completed 75 hard and I will add a clip") without
    # the completion itself being future/hypothetical.
    if apply_future and FUTURE.search(s[:m.start()]):continue
    if apply_future:
     # v4: "how to complete it" is a question, and "people / you /
     # they complete it" is generic — neither is *I* completed it.
     # Skip when a generic subject or "how to" comes before the
     # match and no first-person pronoun does.
     before=s[:m.start()].lower()
     if 'how to' in before:continue
     # v4: only the 40 chars right before the match count as the
     # subject — "I think ... people who start actually complete it"
     # has an "I" far earlier, but the subject of "complete" is people.
     near=before[-40:]
     if re.search(r"\b(people|you|they|someone|anyone)\b",near) and not re.search(r"\b(i|we)\b",near):continue
    if category=='quit':
     # v4: a quit about a previous attempt is not this attempt's
     # outcome. Skip when the sentence says "last time" / "previous
     # attempt", or mentions a day number higher than the last
     # title's day (Day 36 failure in a Day 9 video).
     # v7: these guards are LOCAL to the match (±150 chars), not
     # the whole sentence — auto-captions can be one 35,000-char
     # run-on sentence (Morgan Green), where "last time" 25,000
     # chars away is unrelated to "ended up stopping".
     _win=s[max(0,m.start()-150):m.end()+150]
     if re.search(r"\b(last time|last attempt|previous attempt|previous time)\b",_win,re.I):continue
     if tday is not None:
      days=[int(n) for n in re.findall(r'day[ -]?(\d+)',_win.lower())]
      if days and max(days)>tday:continue
     # v7: a quit the speaker immediately retracts in the
     # neighbouring sentences ("However, I have stuck to it. I'm
     # continuing to do it ... I might as well finish") is not a
     # quit. "I kept going" alone does not retract it.
     _ctx=' '.join(ss[max(0,i-2):min(len(ss),i+3)])
     if QUIT_CANCEL.search(_ctx):continue
     # v4: "I quit" with no object, in a job context (Aiden
     # Escobedo: "Good luck having an employee then. So yeah, I
     # quit."). Check the neighbouring sentences for job words.
     if p.startswith(r'i (?:quit|gave up)'):
      ctx=' '.join(ss[max(0,i-3):min(len(ss),i+4)]).lower()
      if re.search(r"\b(employee|employer|boss|job)\b",ctx):continue
    hits.append(p)
  return sorted(set(hits))
 def restart_matches():
  # v4: restart must be first-person ("I'm starting over", "I'll
  # retry") and not negated ("I'm NOT restarting it"). Generic
  # rule explanations ("if you fail a phase you have to restart")
  # and caption noise ("start over the front car") have no "I".
  # v5: "tired of starting over" is past motivation, not a restart
  # of this attempt (Sara Michele: "tired of feeling stuck, tired
  # of starting over, tired of making promises"). Skip when
  # "tired of" / "sick of" / "fed up with" immediately precedes
  # the match. Also skip when the subject in the 20 chars before
  # the match is generic (you/people/they) with no first-person
  # pronoun there ("you do start over" is a rule statement).
  # A genuine restart ("I was tired of failing, so I'm starting
  # over") is not skipped: "tired of" is not immediately before it.
  hits=[]
  for s in ss:
   for p in OUTCOMES['restarted_or_reset']:
    m=re.search(p,s,re.I)
    if not m:continue
    before=s[:m.start()].lower()
    # v6: the "I" must be the governing subject — in the 40 chars
    # right before the match, not anywhere in a long run-on sentence.
    # KD SHARMA's garbled "start over the front car" had an "I"
    # hundreds of chars earlier in the sentence and no "I" nearby.
    if not re.search(r"\b(i|i'm|i'll|we|we're|we'll|my)\b",before[-40:]):continue
    # v7: a restart that is only planned, not happening, is not a
    # restart. "I will start over", "I'm going to start over",
    # "I'll retry", "I'm ready to restart", "I need to restart"
    # are intentions — they must not create a restarted label, and
    # must not beat a real quit in the same video (Azula: "I gave
    # up ... I'm going to start over ... come Monday morning I'm
    # gonna do it"). Present tense still counts: "I am starting
    # over tomorrow, back to day one" has no future marker before
    # the match, only the timing word "tomorrow" after it.
    if re.search(r"\b(will|going to|gonna|i'll|i will|ready to|need to|want to|plan to|planning to|intend to|about to)\b",before[-40:]):continue
    if re.search(r"\b(not|n't|never)\b.{0,20}$",before):continue
    if re.search(r"\b(?:tired|sick) of\s*$",before):continue
    if re.search(r"\bfed up with\s*$",before):continue
    # v5: the governing subject is the LAST pronoun before the match,
    # not any pronoun earlier in the sentence — "I think you should
    # start over" is you, not I, even though an "I" appears earlier.
    pron=[m.group(1) for m in re.finditer(r"\b(you|people|they|someone|anyone|i|i'm|i'll|we|we're|we'll|my)\b",before[-40:])]
    if pron and pron[-1] in ('you','people','they','someone','anyone'):continue
    hits.append(p)
  return sorted(set(hits))
 comp=[] if body_comp_blocked else sent_matches(OUTCOMES['completed_or_day_75'],apply_future=True,category='completed')
 # v4: a sentence that says both "today is day 75" and "fail the
 # challenge" is a failure, not a completion (Sam Mcklveen). Drop
 # completion matches from any sentence that also matches a STRONG
 # quit pattern. "not continuing" is deliberately excluded here: "my
 # 75 days have been completed ... I am not continuing this challenge
 # further" (Fit With Sarita) is a completion followed by stopping,
 # not a quit.
 if comp:
  quit_pats=[p for p in OUTCOMES['explicitly_quit_or_stopped'] if not p.startswith('not ') and not p.startswith("didn")]
  comp2=[]
  for p in comp:
   # keep the pattern only if some sentence matches it without
   # also matching a quit pattern
   keep=False
   for s in ss:
    if re.search(p,s,re.I) and not any(re.search(q,s,re.I) for q in quit_pats):
     # also re-check the future-before-match rule for this sentence
     m=re.search(p,s,re.I)
     if m and FUTURE.search(s[:m.start()]):continue
     keep=True;break
   if keep:comp2.append(p)
  comp=sorted(set(comp2))
 if not comp and not body_comp_blocked:
  strong_quit=[p for p in OUTCOMES['explicitly_quit_or_stopped'] if not p.startswith('not ') and not p.startswith("didn")]
  for s in ss:
   if re.search(r'day 75',s,re.I) and DAY75_CUE.search(s) and not FUTURE.search(s) and not any(re.search(q,s,re.I) for q in strong_quit):
    comp=['day 75 + present-tense cue'];break
 if comp:return 'completed_or_day_75',('high' if len(comp)>=2 else 'medium'),comp
 q=sent_matches(OUTCOMES['explicitly_quit_or_stopped'],category='quit')
 rst=restart_matches()
 if q and rst:
  # v4: when the last video says both "I gave up" and "I'm going to
  # start over" (Azula), the one stated LAST is the outcome — she
  # quit the attempt and is restarting a new one, so restarted wins.
  # The reverse order (restart, then quit) would give quit instead.
  def last_pos(patterns):
   best=-1
   for i,s in enumerate(ss):
    for p in patterns:
     m=re.search(p,s,re.I)
     if m:best=max(best,i*100000+m.start())
   return best
  if last_pos(OUTCOMES['restarted_or_reset'])>last_pos(OUTCOMES['explicitly_quit_or_stopped']):
   return 'restarted_or_reset',('high' if len(rst)>=2 else 'medium'),rst
  return 'explicitly_quit_or_stopped',('high' if len(q)>=2 else 'medium'),q
 if q:return 'explicitly_quit_or_stopped',('high' if len(q)>=2 else 'medium'),q
 if tsig=='completed':return 'completed_or_day_75','medium',['title: day 75 / completed / finale']
 if rst:return 'restarted_or_reset',('high' if len(rst)>=2 else 'medium'),rst
 if tsig=='quit':return 'explicitly_quit_or_stopped','medium',['title: fail/quit']
 if tsig=='restarted':return 'restarted_or_reset','medium',['title: starting over / restart']
 # v4: health + stopping words must be in the SAME sentence, and
 # "didn't quit" / "did not quit" is not a stop (Kz journey: "bad
 # pain, but we didn't quit" — he kept going).
 # v5: that negation is now checked in the neighbouring sentences
 # (±3) as well, mirroring the Aiden job-word guard — in garbled
 # run-on transcripts the "we didn't quit" can sit a fragment away
 # from the "pain" match. A genuine paused case (Millicent, flu)
 # has no such negation nearby, so it is unaffected.
 health_hits=[]
 for i,s in enumerate(ss):
  hp=[p for p in OUTCOMES['paused_health_or_injury'] if re.search(p,s,re.I)]
  if not hp or not HEALTH_STOP.search(s):continue
  ctx=' '.join(ss[max(0,i-3):min(len(ss),i+4)])
  if CONTINUATION.search(ctx):continue
  health_hits.extend(hp)
 if health_hits:return 'paused_health_or_injury','medium',sorted(set(health_hits))
 still_hits=[]
 for s in ss:
  if FINALE.search(s):continue
  if NEG_STILL.search(s):continue
  for p in OUTCOMES['still_participating_at_last_video']:
   if re.search(p,s,re.I):still_hits.append(p)
 if still_hits:return 'still_participating_at_last_video','medium',sorted(set(still_hits))
 return 'no_explicit_stopping_acknowledgment','low',[]

def _clean_pat(pat):
 # v6: turn a regex into something readable — "(?:it is|this is)
 # (?:currently )?day 75" becomes "it is / this is / currently day 75".
 # v7: a negative lookahead "(?! (?:my )?(?:job|work|school))" used
 # to print as "gave up! my job / work / school" — drop the
 # lookahead and say what it means instead.
 if '(?!' in pat:
  return _clean_pat(pat[:pat.index('(?!')]) + ' (not job/work/school)'
 s=re.sub(r"\\d\+", 'N', pat)
 s=re.sub(r"\(\?:", '', s)
 s=re.sub(r"[()]", '', s)
 s=s.replace('\\b','').replace('\\','').replace('?','').replace('|',' / ')
 return ' '.join(s.split())

def reason_for(outcome,patterns,title=''):
 # v6: a plain-English reason for the label, so a wrong label can be
 # spotted without re-reading the transcript. The CSV's stop_evidence
 # carries the exact quote.
 pats=', '.join(_clean_pat(x) for x in patterns) if patterns else 'no matching pattern'
 if outcome=='completed_or_day_75':
  if patterns and patterns[0].startswith('title:'):
   return f"Last video title signals completion: '{title}'."
  return f"Last transcript states completion ({pats})."
 if outcome=='explicitly_quit_or_stopped':
  if patterns and patterns[0].startswith('title:'):
   return f"Last video title signals quitting/failing: '{title}'."
  return f"Last transcript states quitting or stopping ({pats})."
 if outcome=='restarted_or_reset':
  if patterns and patterns[0].startswith('title:'):
   return f"Last video title signals restarting: '{title}'."
  return f"Last transcript states restarting or starting over ({pats})."
 if outcome=='paused_health_or_injury':
  return f"Last transcript mentions a health word ({pats}) in the same sentence as a stop word, with no continuation ('didn't quit', 'haven't given up', 'not going to quit', 'we did it') nearby."
 if outcome=='still_participating_at_last_video':
  return f"Last video is mid-challenge and the transcript says they are continuing ({pats}), with no completion, quit, or restart statement."
 return "No completion, quit, restart, or health-stop statement was found in the last transcript."

def outcome_class(text,title=''):
 # v6 wrapper: the label logic is unchanged (see _outcome_class);
 # this adds the reason. Returns (category, confidence, patterns, reason).
 oc,oconf,opat=_outcome_class(text,title=title)
 return oc,oconf,opat,reason_for(oc,opat,title=title)

# v7: rows MANUALLY VERIFIED on YouTube (2026-11-08) whose local
# files cannot be trusted to decide the label — garbled
# local-whisper (KD, Millicent), or a later video about a different
# attempt (Morgan). The regex fixes in v7 already produce the same
# labels on clean transcripts; these overrides are the backstop, so
# a garbled local file can never flip a verified verdict back.
# Each entry: creator folder name -> (outcome, plain-English reason).
# No unexamined row is overridden.
VERIFIED_OVERRIDES={
'Alyssa Orlando':('still_participating_at_last_video',"Verified on YouTube 2026-11-08: 'I'm still going strong ... I'm not giving up ... I'm going to just go ahead and complete it' — the 'starting over' is a future plan after completing, for the year program."),
'Azula Jean Vlogs':('explicitly_quit_or_stopped',"Verified on YouTube 2026-11-08: 'I gave up ... I'm going to start over ... come Monday morning I'm gonna do it' — quit this attempt; the restart is a future plan, not yet done."),
'Hunter Fulop':('explicitly_quit_or_stopped',"Verified on YouTube 2026-11-08: 'I'm going to have to end the series and I'll retry in a couple of weeks' — ending this attempt; the retry is future."),
'Lifewithtemeatryus':('still_participating_at_last_video',"Verified on YouTube 2026-11-08: 'I'm just kind of ready to restart' is intention only, in her most productive week on the challenge (Day 60-61)."),
'Morgan Green':('explicitly_quit_or_stopped',"Verified on YouTube 2026-11-08: 'I did for a few weeks whatever and then I ended up stopping' — linked videos are Days 1-14 only; the sheet's Day 75 slot links a 'WHAT I EAT IN A DAY' video, not a Day 75 vlog."),
'KD SHARMA (Kush)':('still_participating_at_last_video',"Verified on YouTube 2026-11-08: Day 23 video, no restart statement in transcript or description, closes saying he will meet viewers tomorrow. The local file is garbled local-whisper."),
'Millicent':('still_participating_at_last_video',"Verified on YouTube 2026-11-08: flu, but 'we did it', 'I'm surprised we haven't given up 7 Days in sick', 'I've got 10 more weeks to go'. The local file spells days out ('day seven/nine')."),
}

def transcripts(c):
 d=c/'subtitles'; best={}
 if not d.is_dir():return []
 for p in d.iterdir():
  if not p.is_file() or p.suffix.lower() not in EXTS or not dateof(p):continue
  k=vid(p)
  if k not in best or pref(p)>pref(best[k]):best[k]=p
 return sorted(best.values(),key=lambda p:(dateof(p),p.name.lower()))

def analyze(c):
 ts=transcripts(c)
 if not ts:return {'creator':c.name,'transcript_count':0,'analysis_status':'no_dated_transcripts'}
 first,last=ts[0],ts[-1]; a,b=textof(first),textof(last); sc,sconf,spat=start_class(a); lt=title_of(last); oc,oconf,opat,oreason=outcome_class(b,title=lt)
 # v7: a manually verified outcome beats whatever the regex saw in
 # the local file. The CSV marks it so the override is visible.
 verified_override='no'
 if c.name in VERIFIED_OVERRIDES:
  oc,oreason=VERIFIED_OVERRIDES[c.name]; oconf='verified'; opat=['verified: manual YouTube check 2026-11-08']; verified_override='yes'
 # NOTE: stopping_acknowledged is still DERIVED from the outcome label,
 # not measured from the text — "no" for a completed creator is
 # tautological, as in v1/v2. Do not report it as a finding.
 stopping='yes' if oc in {'explicitly_quit_or_stopped','restarted_or_reset','paused_health_or_injury'} else 'no'
 opat_ev=[p for p in opat if p in OUTCOMES.get(oc,[])] or ([r'day 75'] if 'day 75 + present-tense cue' in opat else [])
 # v4: a title-based label's evidence is the title, not unrelated
 # body text from the last video.
 if opat and opat[0].startswith('title:'):
  stop_ev=f"Last video title signals {title_signal(lt)}: {lt}"
 else:
  stop_ev=(evidence_for(b,opat_ev) or evidence(b,STOP_SIG) or 'No explicit stopping statement found.')
 return {'creator':c.name,'transcript_count':len(ts),'analysis_status':'analyzed','first_date':str(dateof(first)),'first_transcript':str(first),'first_youtube_id':vid(first),'start_category':sc,'start_confidence':sconf,'start_matched_patterns':' | '.join(spat),'start_evidence':(evidence_for(a,START.get(sc,[])) or evidence(a,START_SIG) or 'No explicit start-reason statement found.'),'last_date':str(dateof(last)),'last_transcript':str(last),'last_youtube_id':vid(last),'last_title':lt,'title_signal':title_signal(lt),'outcome_category':oc,'outcome_confidence':oconf,'outcome_matched_patterns':' | '.join(opat),'outcome_reason':oreason,'verified_override':verified_override,'stopping_acknowledged':stopping,'stop_evidence':stop_ev}

def main():
 OUT.mkdir(parents=True,exist_ok=True)
 rows=[analyze(c) for c in sorted(ROOT.iterdir(),key=lambda p:p.name.casefold()) if c.is_dir()]
 fields=['creator','transcript_count','analysis_status','first_date','first_transcript','first_youtube_id','start_category','start_confidence','start_matched_patterns','start_evidence','last_date','last_transcript','last_youtube_id','last_title','title_signal','outcome_category','outcome_confidence','outcome_matched_patterns','outcome_reason','verified_override','stopping_acknowledged','stop_evidence']
 csvout=OUT/'all_creators_start_stop_analysis_v7.csv'
 with csvout.open('w',newline='',encoding='utf-8') as f:w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
 starts=Counter(r.get('start_category','not_analyzed') for r in rows); outcomes=Counter(r.get('outcome_category','not_analyzed') for r in rows)
 with (OUT/'all_creators_start_stop_category_summary_v7.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(['dimension','category','creator_count'])
  for k,v in sorted(starts.items()):w.writerow(['start_reason',k,v])
  for k,v in sorted(outcomes.items()):w.writerow(['outcome',k,v])
 with (OUT/'all_creators_start_stop_review_v7.txt').open('w',encoding='utf-8') as f:
  f.write('ALL-CREATOR START/STOP TRANSCRIPT REVIEW (v7)\nHeuristic screening output; review evidence before research claims.\nEvidence shown is the sentence(s) that matched the winning category.\n\n')
  for r in rows:
   f.write(f"CREATOR: {r['creator']}\nSTATUS: {r['analysis_status']}\n")
   if r['analysis_status']=='analyzed':
    f.write(f"FIRST: {r['first_date']} | {r['first_transcript']}\nSTART: {r['start_category']} ({r['start_confidence']})\nMATCHED: {r['start_matched_patterns']}\nEVIDENCE: {r['start_evidence']}\nLAST: {r['last_date']} | {r['last_transcript']}\nLAST TITLE: {r['last_title']}\nTITLE SIGNAL: {r['title_signal']}\nOUTCOME: {r['outcome_category']} ({r['outcome_confidence']})\nMATCHED: {r['outcome_matched_patterns']}\nREASON: {r.get('outcome_reason','')}\nSTOP ACKNOWLEDGED: {r['stopping_acknowledged']}\nEVIDENCE: {r['stop_evidence']}\n")
   f.write('\n'+'-'*100+'\n\n')
 print('CREATORS',len(rows),'ANALYZED',sum(r['analysis_status']=='analyzed' for r in rows));print('OUTCOMES',dict(outcomes));print(csvout)

def selftest():
 # (text, title, want) — v2 cases kept, plus the flagged v2 cases.
 cases=[
  ("I know I'm going to get to day 75 and finish strong.",'', 'no_explicit_stopping_acknowledgment'),
  ("I wonder what life will look like on day 75 for me.",'', 'no_explicit_stopping_acknowledgment'),
  ("Today is day 75 and I'm done with the challenge.",'', 'completed_or_day_75'),
  ("Fam, 75 Hard is officially complete. Day 75 of 75 hard is complete.",'', 'completed_or_day_75'),
  ("I failed the 75 hard challenge and I am stopping now.",'', 'explicitly_quit_or_stopped'),
  ("I got to day 69 and end up not finishing with 75 hard.",'', 'explicitly_quit_or_stopped'),
  ("My doctor said I have to stop training because of the injury.",'', 'paused_health_or_injury'),
  ("I saw a doctor last week about my knee. I stopped posting for a while.",'', 'no_explicit_stopping_acknowledgment'),
  ("I already quit my job at Planet Fitness. The management was the problem.",'', 'no_explicit_stopping_acknowledgment'),
  ("I quit 75 hard, I just could not keep going.",'', 'explicitly_quit_or_stopped'),
  ("I'm still on day 50 of 75 hard, see you tomorrow for day 51.",'', 'still_participating_at_last_video'),
  ("This is the finale of my 75 hard journey, we did it.",'', 'completed_or_day_75'),
  ("I am starting over tomorrow, back to day one of 75 hard.",'', 'restarted_or_reset'),
  # v3: tightened completion — "get it done" must not count
  ("And it's like it's given me a kick up the ass, and I don't know whether it's the 75 Hard Challenge with the discipline side of it, which subconsciously it's just given me that boost what I needed to get it done.",'', 'no_explicit_stopping_acknowledgment'),
  ("So during this 75 hard I have felt a little bit like especially at the start I was going through so a hibernation period was head down let's grind let's get this done",'', 'no_explicit_stopping_acknowledgment'),
  # v3: intention to complete must not count
  ("I started 75 hard on June 18th, 2025 with full intentions to complete it.",'I Did 30 Days of 75 Hard... Then I Quit. Here\'s Why.', 'explicitly_quit_or_stopped'),
  # v3: "complete it" / "has been completed" / "it's officially complete"
  ("It's been a pleasure to complete it once again.",'', 'completed_or_day_75'),
  ("So this challenge of mine has been completed recently, but I am not continuing this challenge further.",'', 'completed_or_day_75'),
  ("hello day 75 of 75 hard it's officially complete i've done everything i did my meals did my trainings",'', 'completed_or_day_75'),
  ("it's been 3 months now since I completed 75 hard and I will add in a little clip here",'', 'completed_or_day_75'),
  # v7: a bare future restart ("i'm going to start over ...
  # come monday morning i'm gonna do it") with no quit statement
  # is an intention, not a restart. The full Azula case (with
  # "i gave up") is below, under v4, and now expects quit.
  ("i'm going to start over and i'm not starting over today but come monday morning i'm gonna do it i'm gonna try again",'', 'no_explicit_stopping_acknowledgment'),
  # v3: "fail the challenge" (not just "failed")
  ("all right so today is day 75 of 75 hard the last day we did pretty much fail the challenge uh halfway through",'75 HARD FINALE - DAY 75', 'explicitly_quit_or_stopped'),
  # v3: title quit / title completion
  ("I believe I only got to day 46.",'WHY I FAILED 75 HARD', 'explicitly_quit_or_stopped'),
  ("Baby, we did it. I am about to go technically on my last walk on the 75 part",'75 HARD DAY 75 | I COMPLETED 75 HARD CHALLENGE | WHATS NEXT', 'completed_or_day_75'),
  ("morning 8 fam what's up guys Happy Day 75 yeah I don't really know how to feel about it",'Day 75 of 75 Hard – We Did It Together!', 'completed_or_day_75'),
  ("for the past 75 days I've been living the most disciplined version of my life that I have ever been",'7 Lessons from Finishing 75 Hard', 'completed_or_day_75'),
  # v4: "I Quit the Winter Arc" is not quitting 75 Hard, and the body
  # has no other signal in this snippet — expect no explicit, not quit.
  ("We will be doing some painting, and I will be doing some shaving. I want to go to the body pain.",'I Quit the Winter Arc + UPSC 75 Hard Challenge (Day 10–16)', 'no_explicit_stopping_acknowledgment'),
  # v4: generic subject / "how to" must not count as I completed it
  ("And as we said before, I think it's between 1 and 3% of people who start actually complete it.",'75 Hard - Day 52', 'no_explicit_stopping_acknowledgment'),
  ("I didn't know how to complete it.",'022 - 75 Hard Challenge Day 22', 'no_explicit_stopping_acknowledgment'),
  ("So with phase one, after you complete it, you have to wait 30 days before you can start phase two.",'', 'no_explicit_stopping_acknowledgment'),
  # v4: a past finish in a Day 11 video is not this attempt's outcome
  ("But then you get to point sometimes that if you do finish it, out of spite sometimes like the amount of time that I finished it was out of spite. I remember I was on a road trip in Florida and by the time I finished it toward the end like I was navigating a lot of stuff.",'75 Hard Day 11', 'no_explicit_stopping_acknowledgment'),
  # v4: "I finished it" in present perfect still counts (Amy)
  ("I'm very very pleased I've completed it now. I'm very proud of myself that I've completed it.",'75 hard, Progress pics, How to begin, Pros and cons.', 'completed_or_day_75'),
  # v4: "failed the hardest [at nutrition] ... whenever I finished 75 hard" is a completion, not a quit (Chris Guerra)
  ("it's probably the area where I've really failed the hardest in and quite honestly I just um right whenever I finished 75 hard it was literally like Easter weekend",'079 - I completed 75 Hard 3 months ago... Did I get fat again？？', 'completed_or_day_75'),
  # v4: "not going to give up ... we've come to complete it" is a completion, not a quit (Richard Soon)
  ("I actually wanted to quit this challenge starting day two but I'm so happy that I stuck through it. Today is day 75 of the 75 hard challenge and we've come to complete it because we did not give up on ourselves.",'75 Hard | Day 75 COMPLETE', 'completed_or_day_75'),
  # v4: "I failed" with no object, about a movie, is not a quit (Matt Svatos)
  ("I apologize I failed but they said who's that and then I Googled it and it's it no it wasn't a Tarantino movie. I really recommend thinking about doing 75 hard first of all don't think about it too much you just gotta go",'Bullet Train with Brad Pitt Review | 75 Hard Day 57 DONE!', 'no_explicit_stopping_acknowledgment'),
  # v4: generic rule explanation is not a restart; Day 75 title wins (BEEF1776)
  ("if you fail a phase you have to restart the whole thing just like a 75 hard and um you guys get the gist",'75 HARD： DAY 75 W⧸ DREW ERICKSON', 'completed_or_day_75'),
  # v4: "why I'm NOT restarting it" is a quit, not a restart (Josh Bayless)
  ("let's talk about 75 hard and how I failed on day 69 and why I'm not restarting it",'I FAILED - 75 Hard and Relaunching my OWN BRAND', 'explicitly_quit_or_stopped'),
  # v4: failure at Day 36 in a previous attempt, now on Day 8, is still (Brandon Eastman)
  ("i failed the challenge when i went through it this last time and now i'm on day 8 on monday 8 or 9 right now i'm not quite sure i'll have it in the title what day i'm actually on but i failed at day 36 because i failed to take a progress picture",'Why You NEED To Start 75 Hard Today! | 75 Hard Day 9', 'still_participating_at_last_video'),
  # v4: "when I'm done" is not done (Sara Michele); "results" title cue removed
  ("I feel so like accomplished and so refreshed when I'm done.",'75 Hard FINAL WEEK | how 75 days of discipline changed me (results, before and after)', 'no_explicit_stopping_acknowledgment'),
  # v4: hyphenated DAY-75 title counts (Gireesh Fitness)
  ("This challenge is completely complete. You can start with excitement, or you can push the limits.",'015 - DAY-75 of 75 Hard Challenge', 'completed_or_day_75'),
  # v4: "75 HARD - End" title counts (Get Healthy with Chris and Ashley)
  ("we are going to talk about our second round remember 75 hard challenge that we did. What about your final final result yeah so overall um I've lost almost 20 pounds",'Round 2 - 75 HARD - End - See the *AMAZING* before and after pics inside!!!', 'completed_or_day_75'),
  # v4: job-quit context in neighbouring sentences (Aiden Escobedo)
  ("Good luck having an employee then. So yeah, I quit. So yeah, that was that was kind of one of the reasons why I quit. So, with that being said, I quit.",'Day 16/75 hard OLT SERIES', 'no_explicit_stopping_acknowledgment'),
  # v4: "bad pain, but we didn't quit" is not paused; Day 10 means still (Kz journey)
  ("We had to go to the gym, it was a bad turn, but we came back, we were able to fall, we were able to do a bad pain, but we didn't quit. And we were ready to complete the whole plan, but we were wanting to complete the whole plan. We were on day 10 of the challenge and we kept going.",'I Quit the Winter Arc + UPSC 75 Hard Challenge (Day 10–16)', 'still_participating_at_last_video'),
  # v7: v4 expected restarted here (restart stated last wins),
  # but the manual YouTube check showed the restart is only a
  # future plan — "come Monday morning I'm gonna do it" — while
  # the quit ("I gave up") already happened. Quit wins.
  ("so 75 hard happy day i gave up and i'm honestly i'm more happy about that than continuing i know i said that i didn't want to start over because 75 days was my time limit but i'm going to start over and i'm not starting over today i'm gonna go pick out on fried pickles",'75 Hard: Starting Over', 'explicitly_quit_or_stopped'),
  # v4: caption-noise "start over" with no first person is not a restart (KD SHARMA)
  ("those toes kabaddo man stand-up round pig a stand-up round others today here kada oka bill cool who's kabaddo stomane a lack of record start over the front car bad car is a lack of work out",'024 - 75 Hard Day Challenge Day 23 God sb aapke bhrose hai', 'no_explicit_stopping_acknowledgment'),
  # v5: "tired of starting over" is past motivation, not a restart (Sara Michele, full v4 evidence)
  ("75 days ago, I started this challenge because I was tired of feeling stuck, tired of starting over, tired of making promises to myself and not following through. And the final rule is no skipping, no compromising, or you do start over.",'75 Hard FINAL WEEK | how 75 days of discipline changed me (results, before and after)', 'no_explicit_stopping_acknowledgment'),
  # v5: "you do start over" as a rule statement is not a restart (Sara Michele, second sentence alone)
  ("And the final rule is no skipping, no compromising, or you do start over.",'', 'no_explicit_stopping_acknowledgment'),
  # v5: a genuine restart after "tired of failing" must still count — "tired of" is not immediately before the match
  ("I was tired of failing, so I'm starting over tomorrow, back to day one of 75 hard.",'', 'restarted_or_reset'),
  # v5: generic "you should start over" is not a restart
  ("I think you should start over if you fail.",'', 'no_explicit_stopping_acknowledgment'),
  # v5: health + stop in one sentence, "didn't quit" in the NEXT sentence — not paused (Kz journey, neighbouring-sentence negation)
  ("We had a bad pain in my knee and I had to stop training for a week. But we didn't quit the challenge, we kept going. Today is day 10 of 75 hard.",'I Quit the Winter Arc + UPSC 75 Hard Challenge (Day 10–16)', 'still_participating_at_last_video'),
  # v5: a genuine paused case with no "didn't quit" nearby must still count (Millicent, flu)
  ("Today I'm feeling the strain of the flu and it's painful, I had to stop my workout today. I'm sick and I can't keep going like this.",'', 'paused_health_or_injury'),
  # v6: real YouTube-verified cases from the Tier 1 manual check.
  # Sara Michele — "quite" must not read as "quit", and "It is
  # currently day 75" / "finishing off 75 Hard" / "the day after
  # 75 Hard" must read as completion, not a pause.
  ("I learned quite a bit about myself and about my body and that not necessarily every single day could be super intense or that could lead to an injury, which it actually did for me. Luckily, it was minor. I recovered super quick, but those couple days I did have to adjust my workouts ever so slightly in order to successfully complete my workouts. It is currently day 75 of 75 Hard. We are finishing off 75 Hard with an all-around cardio day. The day after 75 Hard, I weigh 148 lb.",'75 Hard FINAL WEEK | how 75 days of discipline changed me (results, before and after)', 'completed_or_day_75'),
  ("I learned quite a bit about myself and that could lead to an injury, which it actually did for me.",'', 'no_explicit_stopping_acknowledgment'),
  # v6: Kz journey — "painting" must not read as "pain", and a
  # "didn't quit" in the same sentence cancels a pause.
  ("We will be doing some painting, and I will be doing some shaving. I want to go to the body pain. We had a bad pain, but we didn't quit.",'I Quit the Winter Arc + UPSC 75 Hard Challenge (Day 10–16)', 'no_explicit_stopping_acknowledgment'),
  # v6: Kz journey — "not going to quit / not going to stop" is a
  # continuation, not a pause, and Day 15 means still going.
  ("I decided to quit the strict version for three days because of fever. But I'm not going to stop here guys. We will complete the full 90 days. I'm not going to quit. Today is day 15 of the challenge and we kept going.",'I Quit the Winter Arc + UPSC 75 Hard Challenge (Day 10–16)', 'still_participating_at_last_video'),
  # v6: KD SHARMA — an "I" hundreds of chars earlier in a long
  # run-on sentence must not make caption noise a restart.
  ("I went to the gym today and I did my workout and I read my book and I drank my water and then the coach said something about the rules and start over the front car bad car is a lack of work out",'024 - 75 Hard Day Challenge Day 23 God sb aapke bhrose hai', 'no_explicit_stopping_acknowledgment'),
  # v6: Millicent — flu, but "we did it", "haven't given up" and
  # "10 more weeks to go" mean she kept going, not paused.
  ("I didn't think I'd be able to do the workout today but we did it, it was a bit harder than usual because today I'm feeling the strain of the flu, I'm feeling the strain of the flu but we did it, that one was a bit painful but it's okay, it's fine, we move. I'm surprised we haven't given up, 7 days in sick. Today is day 9 of 75 hard, I've got 10 more weeks to go.",'034 - The flu got me good y\'all | Day 7-9 #75Hard', 'still_participating_at_last_video'),
  # v7: real YouTube-verified cases from the full manual check.
  # Alyssa Orlando — future "starting over" after completing, plus
  # "still going strong" / "still fighting through" / "not giving up".
  ("yeah, I'm still going strong. I'm still fighting through. That one day did throw me off unfortunately, but I'm not giving up. And yeah, I'm going to just go ahead and complete it because why not? I want to definitely see the results and I will definitely be starting over so that I can complete the year challenge with no like mess ups.",'75 Hard Week 7 | Come to Minnesota with Me', 'still_participating_at_last_video'),
  # v7: Hunter Fulop — "end the series" + future "retry" is a quit.
  ("so it's only been less than 2 weeks and I've been slacking a lot barely getting my stuff done even some days I haven't even got my stuff done just shrugged it off so technically I should be on day like three now so I'm going to have to end the series and I'll retry in a couple of weeks probably",'75 Hard day 11-Shoulder Day', 'explicitly_quit_or_stopped'),
  # v7: Lifewithtemeatryus — "ready to restart" is intention only;
  # Day 60/61 in the same video means she is still going.
  ("Welcome to day 60. I'm just so glad we're on day 60. I'm just kind of ready to restart. I feel like I just need to restart, redo my plan, and really just try to knuckle down and get my act together. Welcome to day 61.",'Productive Week Vlog: 5AM Workouts, WIEIAD, seeing RESULTS, Mindset Work & 75 Hard Updates', 'still_participating_at_last_video'),
  # v7: Morgan Green — "ended up stopping" beats the "Life Post
  # 75 Hard" title. Body quit outranks title completion.
  ("I also wanted to chat a little bit about like post trying 75 hard so as you know like I did for a few weeks whatever and then I ended up stopping and you know I feel like everyone's like oh what now like what do you do after",'Wellness Day In My Life: Creatine Journey & Life Post 75 Hard', 'explicitly_quit_or_stopped'),
  # v7: a genuine present-tense restart still counts, even with
  # "tomorrow" as timing ("I am starting over tomorrow").
  ("today I am starting officially round two of 75 hard I did my first round of 75 hard last summer I am starting over with 75 hard day one",'75 Hard - Day 1 - Let\'s Gooooooo!!!', 'restarted_or_reset'),
  # v7: "had to end that challenge" is a quit (Anthony Perschon).
  ("i believe i only got to day 46 and the reason behind that was we just weren't getting anything done so that's why i had to end that challenge",'WHY I FAILED 75 HARD', 'explicitly_quit_or_stopped'),
  # v7: "I've completed it" in present perfect still counts (Amy).
  ("I'm very very pleased I've completed it now. I'm very proud of myself that I've completed it. So that's it guys. End of the 75 hard.",'75 hard, Progress pics, How to begin, Pros and cons.', 'completed_or_day_75'),
  # v7: "day d+" cosmetic bug — the reason for a still label
  # built from "day 60" must read "day N", not "day d+".
  ("Welcome to day 60. I'm just so glad we're on day 60.",'', 'still_participating_at_last_video'),
 ]
 bad=0
 for text,title,want in cases:
  got,_c,_p,_r=outcome_class(text,title=title)
  ok='OK ' if got==want else 'FAIL'
  if got!=want:bad+=1
  print(f"{ok} want={want} got={got} :: {text[:70]}")
 print('SELFTEST', 'PASS' if bad==0 else f'{bad} FAILURES', f'({len(cases)} cases)')
 return bad

if __name__=='__main__':
 if '--selftest' in sys.argv:raise SystemExit(1 if selftest() else 0)
 main()
