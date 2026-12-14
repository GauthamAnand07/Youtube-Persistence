# Video-by-video continuation and weekly predictions

Run these commands from the repository root on pastoral. Set the common
observation date to the last date through which the included channel
histories were actually collected. The latest upload date and the date
you run the script are different quantities. For channels collected at
different times, confirm a common fully observed interval before using
the shared date option.

```bash
OBSERVED_THROUGH=YYYY-MM-DD  # Replace with the verified collection date.
```

## 1. Inspect the continuation labels

```bash
python -u Code/Model/day75/train_continuation.py \
  --observed-through "$OBSERVED_THROUGH" --audit-only \
  --output results/continuation_audit
```

Read `audit.json` for class counts. An upload is positive if the same
attempt has another upload dated 1–7 days later, inclusive. A negative
means there was no such upload in the observed seven-day window. A row
with less than seven days of follow-up is left out. A same-date second
upload is outside the target since the manifests lack upload times.
The manifest's attempt assignments are treated as fixed annotations.
The cutoff clock starts at the first upload assigned to the attempt.
By default, anchor uploads must occur within the first 75 elapsed days.

## 2. Train the posting-history reference

```bash
python -u Code/Model/day75/train_continuation.py \
  --observed-through "$OBSERVED_THROUGH" --suite posting \
  --output results/continuation_posting
```

Posting features are elapsed days since first upload, upload and active-day
counts so far, count in the past seven days including the current day, days
since the latest and prior upload dates, and mean and max gaps between
active dates. On an upload row, the history includes that video and uploads
on earlier dates. For same-day uploads the features never assume an order
within that day.

## 3. Compare the latest transcript and within-attempt change

See [ENCODER_SETUP.md](ENCODER_SETUP.md) to install a compatible CPU encoder and run a real one-caption check.

```bash
python -u Code/Model/day75/train_continuation.py \
  --observed-through "$OBSERVED_THROUGH" --suite text \
  --output results/continuation_text
```

The text suite runs posting alone, posting plus the current frozen
MiniLM embedding, and posting plus the embedding and its cosine distance
from the mean of the earlier video embeddings. Missing change values, for
example on a first video, are handled by fold-local imputation. The baseline
from this run is the paired reference for the text models.

## 4. Compare face and pose changes separately

```bash
python -u Code/Model/day75/train_continuation.py \
  --observed-through "$OBSERVED_THROUGH" --suite all \
  --output results/continuation_all
```

This suite adds two models. Each uses posting, the current video's visual
descriptors for either OpenFace or OpenPose, and the signed differences
from the mean of that descriptor across earlier videos. All models in this
suite use rows with usable current text, face, and pose. Start with logistic
regression. Add `--mlp` and choose a fresh output directory if you want
the matched neural comparison for posting plus text change. The MLP sweeps
16 or 32 hidden units and two L2 penalties with the L-BFGS optimizer.

## 5. Update Day 75 predictions on weekly checkpoints

```bash
python -u Code/Model/day75/train_weekly.py \
  --observed-through "$OBSERVED_THROUGH" --weeks 1 2 3 4 --suite posting \
  --output results/weekly_day75_posting
```

Each row predicts the repository's documented Day 75 outcome using data
available through that checkpoint. The latest content, when requested,
averages uploads on the most recent observed upload date. Include the same
attempt at multiple checkpoints and keep its creator in one fold. Explicit
quits, restarts, and the `no_explicit_stopping_acknowledgment` category
count as noncompletion. The latter is assumed noncompletion. Attempts
still participating at their last video are excluded. Without an event CSV,
this is a retrospective analysis and
can include checkpoints after an attempt was already known to have ended.
Supply `--events reviewed_events.csv` to exclude checkpoints at or past
a reviewed terminal event or observation end. Attempts absent from the
optional CSV retain the retrospective rules.

## Optional: documented stop or restart in the next week

First create a reviewed CSV with columns `attempt_id,event_type,event_date`.
Use one row per reviewed attempt. The event types are `stop`, `restart`,
`complete`, and `censored`. For the first three, enter the date the event
became observable. For `censored`, enter the last date through which its
status could be observed. Dates must be on or after the first included upload
and within the dataset's observation period. A last upload by itself gives
no evidence of a stop date.

```bash
python -u Code/Model/day75/train_stopping.py \
  --observed-through "$OBSERVED_THROUGH" --events reviewed_events.csv \
  --audit-only --output results/stopping_audit
python -u Code/Model/day75/train_stopping.py \
  --observed-through "$OBSERVED_THROUGH" --events reviewed_events.csv \
  --suite posting --output results/stopping_posting
```

This fits a one-week conditional risk model for reviewed attempts at risk
at the checkpoint. Completion in an interval is a competing outcome and
gets a zero for that interval, with no later at-risk rows. Incomplete
follow-up without an event is excluded. The script reports conditional
risks. Estimating a trajectory for remaining active would also require
accounting for completion and how future inputs are obtained.

## Results and W&B

Append `--wandb-mode online --wandb-project 75hard-day75 --wandb-name RUN_NAME`
to a training command if you want to send aggregate scores and grid results
to W&B. Reuse the existing environment and login. Each command needs a
fresh output directory.

Read `audit.json` for coverage, `fold_metrics.csv` for paired scores,
and `summary.csv` for mean fold scores. `oof_predictions.csv` has one
held-out prediction per eligible row. This file and the anchor table stay
local. Scores are reported both per row and with each validation creator
given equal total weight within the fold and checkpoint. The grid is chosen
by ordinary inner-fold ROC AUC. Check negative-class average precision for
the rarer no-return outcome. Checkpoint ROC AUC and average precision are
blank when that fold contains a single class at that checkpoint.

All suites train on development creators with nested creator-grouped
folds. Within a suite, the cohort and splits are shared by models. Across
suites, missing content can change the cohort and folds. Refer to each
comparison's own posting reference.
