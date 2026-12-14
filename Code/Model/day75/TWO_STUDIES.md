# Two 75 Hard prediction studies

Run from `~/docs/Youtube-Persistence` on pastoral in the `video` environment.
Each command needs a fresh output directory. See [ENCODER_SETUP.md](ENCODER_SETUP.md) to install a compatible CPU encoder and run a real one-caption check. Use the activated encoder environment for the commands below and run `wandb login` if needed.

## A. First seven days of uploads to documented Day 75 completion

```bash
python -u Code/Model/day75/train_neural.py \
  --cutoffs 7 --window-origin first-upload \
  --output results/study_a_week1 \
  --wandb-mode online --wandb-project 75hard-day75 --wandb-name study-a-week1
```

This runs the logistic baselines, the separate face and pose ablations,
the two simple fusion rules, frozen sentence embeddings, and the matched
neural comparison. Use `train_baselines.py` with the same flags and a fresh
output directory if you want to run only the TF-IDF and visual baselines
while setting up the encoder.

The first-upload clock includes the first seven calendar days starting on
the first upload assigned to that attempt. The clock measures the public
YouTube series. The challenge may have started earlier. Attempt assignments
remain retrospective. When you describe the finding, audit whether any
input video already announces an outcome. To compare with the earlier
retrospective window, rerun with `--window-origin manifest` and a fresh
output directory. Compare eligibility and class counts in `cohort.json`
before interpreting any difference across clocks.

Within one run, all models share the same cohort and folds. The cleanest
tests are posting plus OpenFace versus posting, posting plus OpenPose versus
posting, posting plus MiniLM versus posting plus TF-IDF, and the matched
sentence-fusion MLP versus logistic regression. The outcome is documented
completion. Explicit stops, restarts, and the
`no_explicit_stopping_acknowledgment` category count as noncompletion. The
last of these is assumed noncompletion and keeps its original manifest
label. Attempts still participating at their last video are excluded.

## B. Current upload to another same-attempt update within seven days

The example uses the observation date from Lydia's audit.

```bash
python -u Code/Model/day75/train_continuation.py \
  --observed-through 2026-11-15 --suite all --mlp \
  --output results/study_b_next_upload \
  --wandb-mode online --wandb-project 75hard-day75 --wandb-name study-b-next-upload
```

The run includes posting history, posting plus the latest embedding,
posting plus text change, and separate face-change and pose-change models.
It also tests logistic regression and a small MLP on the same posting and
text-change inputs. A positive row has another same-attempt upload on a
later date in the next seven days. A negative row has a full seven observed
days with no such update. This includes both temporary breaks and final
uploads. The folds group all uploads and attempts from the same creator.

For a text-only comparison with more potential rows, repeat with
`--suite text --mlp` and a fresh directory. `--suite posting` runs the
audit's broadest eligible cohort without extracting content. All three
suites rerun posting on the corresponding cohort. Use the posting result
from the same suite when judging gains.

## What to open after each run

| Output | How to use it |
| --- | --- |
| `REPORT.md` | Read the outcome, evaluation design, model inputs, and fold comparison tables together |
| `model_guide.csv` | Look up what each model uses and which research question it addresses |
| `paired_comparisons.csv` | Look for the mean gain, range of gains, and number of held-out folds favoring each model |
| `cohort.json` or `audit.json` | Record eligibility, label balance, and modality coverage |
| `fold_metrics.csv` and `sweep.csv` | Inspect variability across held-out creator folds and which settings were selected |
| W&B `interpretation/*` | View the model guide and paired comparisons alongside the score and gain charts |

A positive paired difference favors the model column over the reference
column. Use Study A's held-out ROC AUC to compare ranking of known finishers.
For Study B, use the creator-weighted rows and inspect average precision
for seven-day gaps. The positive outcome is common, so a high overall
accuracy can hide poor detection of gaps. Fold ranges describe variability
in this run. Neither study treats videos from the same creator as
independent train/test examples.
