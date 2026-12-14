# Day 75 prediction from early YouTube uploads

Do transcripts or visual features improve prediction of reaching Day 75 beyond
upload timing and frequency? Run from the repository root on pastoral with
Python 3.10 or newer, pandas, and scikit-learn 1.2 or newer.

## Choose an experiment

| Training script | Experiment definition | What it runs |
| --- | --- | --- |
| `train_posting.py` | `experiments/posting.py` | Posting baseline from the committed manifests |
| `train_baselines.py` | `experiments/baselines.py` | Posting, transcript, visual, and fusion baselines on matched attempts |
| `train_neural.py` | `experiments/neural.py` | The same baselines plus sentence embeddings and a fusion MLP |

```bash
python Code/Model/day75/train_posting.py --cutoffs 3 7 14 --output results/day75_posting
python Code/Model/day75/train_baselines.py --output results/day75_week1
```

Each command requires a fresh output directory. The default channel root is
`/mnt/storage/data/75hard/Youtube Data Collection/channel_downloads`. Set
`--channel-root` if the data lives elsewhere. Existing `train.py` commands
still work, including `--posting-only` and `--sentence-embeddings`.

## Where to make changes

| Change | File |
| --- | --- |
| Choose features or models for an experiment | `experiments/` |
| Change the logistic regression or MLP hyperparameter grid | `models/logistic.py` or `models/mlp.py` |
| Change fold-local numerical or TF-IDF preprocessing | `models/search.py` |
| Change data eligibility or feature aggregation | `data.py` |
| Change caption and visual feature reading or the sentence encoder | `features.py` or `embeddings.py` |
| Change creator grouping or scoring | `evaluation.py` |
| Change the shared run, file outputs, or W&B output | `training.py` or `tracking.py` |

## Follow progress and log to W&B

The terminal reports channel indexing, feature extraction progress roughly
every 15 seconds, and each model and fold as tuning runs. The initial
feature pass reads each video's files once across all requested windows.

Install W&B in the active environment and log in once on pastoral.

```bash
python -m pip install wandb
wandb login
python -u Code/Model/day75/train_baselines.py --cutoffs 3 7 14 \
  --output results/day75_windows_wandb --wandb-mode online \
  --wandb-project 75hard-day75 --wandb-name day3-day7-day14
```

Use the run URL printed at startup. Add `--wandb-entity YOUR_TEAM` if the
project belongs to a W&B team. The run shows live extraction counts and
outer-fold metrics. Each completed cutoff adds model comparison and
ROC AUC gain charts, alongside a table of all inner-CV configurations.
The script runs the hyperparameter search locally and reports it to one
W&B run. It sends aggregate metrics and configuration. Transcripts,
visual features, creator IDs and per-attempt predictions are kept local.

Use `--wandb-mode offline` to record a run locally and sync it later with
`wandb sync` and the offline run directory printed by the SDK. Leaving out
the tracking flags gives you terminal progress and CSV results.

## Optional sentence embeddings and neural fusion

See [ENCODER_SETUP.md](ENCODER_SETUP.md) to install a compatible CPU encoder and run a real one-caption check. Start with a single window. Keep the W&B flags if you want the new models in the same dashboard.

```bash
python -u Code/Model/day75/train_neural.py --cutoffs 7 \
  --output results/day75_neural_week1 --wandb-mode online \
  --wandb-project 75hard-day75 --wandb-name week1-neural
```

MiniLM encodes caption chunks locally with frozen pretrained weights. The
initial model load may download weights. Pass `--sentence-model /path/to/model`
to use a local checkpoint and `--sentence-device cuda` if you want GPU
inference. Each video's chunk vectors are averaged with token-count weighting,
then the available video vectors are averaged equally within the attempt. The
classifier still uses one row per attempt.

| Model | Features and classifier |
| --- | --- |
| `sentence_logistic` | Sentence embeddings with logistic regression |
| `sentence_fusion_logistic` | Sentence embeddings, posting, and visual summaries with logistic regression |
| `sentence_fusion_mlp` | The same three inputs with a one-hidden-layer neural network |

Compare `sentence_logistic` with `transcript` for the text representation.
Compare `sentence_fusion_mlp` with `sentence_fusion_logistic` for the effect
of adding a hidden layer with the same inputs. The MLP sweeps 16 or 32 hidden
units and L2 penalties of 0.01 or 0.1 in the inner folds. Both models use the
same outer creator folds and same eligible attempts as the original baselines.
The encoder stays frozen throughout. Both fusion models use an unordered
summary of the clips in each window.

## Inputs and evaluation

- **Outcome.** The existing `completed_or_day_75` label identifies success.
  Explicit stops and restarts are negative outcomes for that attempt. The
  `no_explicit_stopping_acknowledgment` category is coded as assumed noncompletion
  and retains its original manifest label in the outputs. Attempts labeled
  `still_participating_at_last_video` are excluded from training and scoring.
- **Observation window.** The window includes uploads from relative day 1
  through the requested cutoff, inclusive. Relative day comes from upload date
  and the start date assigned in the manifest. The elapsed upload day can
  differ from the challenge day stated in a video. Full comparisons require at
  least one readable transcript, one video with usable OpenFace features, and
  one with usable OpenPose features in the window.
- **Posting baseline.** Upload count, active posting days, first and last
  upload days, and mean and maximum gaps between active days.
- **Transcript baseline.** TF-IDF of caption text pooled by attempt. Caption
  discovery prefers local Whisper captions, then original English captions,
  then English captions. Video filenames and titles are used for file matching
  only. The word n-gram sweep uses unigrams and unigrams plus bigrams.
- **Visual baseline.** Means and standard deviations for OpenFace action units,
  gaze, and head rotation on frames sampled at a stride of 10. The loader uses
  successful detections with confidence of at least 0.8 when those columns are
  available. OpenPose supplies elbow and knee angles from its extracted CSVs.
  Each frame uses the person with the highest mean keypoint confidence, which
  can be someone other than the creator. Per-video summaries are averaged
  within the attempt. The classifier uses no visual frame counts or detection
  rates.
- **Fusion.** Posting plus transcript, posting plus visual, and all three
  concatenated before fitting a classifier. Late fusion averages probabilities
  from the three independently tuned single-modality classifiers with equal
  weights. The intercept-only reference predicts the training fold prevalence.
- **Sweep.** Logistic regression tests C values of 0.01, 0.1, 1 and 10. Inner
  creator-grouped folds select by ROC AUC. Outer creator-grouped folds evaluate
  on unseen creators from the development split. Scaling, imputation and TF-IDF
  fitting happen within training folds. Every model in a window uses the same
  folds. The sealed creator files are outside this workflow.

## Reading the results

| File | Contents |
| --- | --- |
| `cohort.json` | Counts by outcome, exclusions, usable content by modality, and run settings |
| `summary.csv` | Mean outer-fold ROC AUC, average precision, balanced accuracy, and paired differences against posting |
| `fold_metrics.csv` | Individual fold scores, class counts, and paired differences |
| `oof_predictions.csv` | One out-of-fold probability per attempt and model, with the fold assignment |
| `sweep.csv` | Every inner-CV setting and score, with the selected configuration marked |

Start with the ROC AUC differences between `posting` and
`posting_plus_transcript`, `posting_plus_visual`, and `early_fusion`.
Fold standard deviations describe variability across folds. The cohort can
change with the cutoff, so cross-window score changes also reflect shifts in
which attempts are eligible.

These are exploratory retrospective results. Someone may have already
stopped, announced a restart, or discussed a previous attempt in an input
video. Audit those cases and establish event timing before interpreting the
scores as prospective prediction of future challenge completion. Upload
context, including filming style and whether a video shows one or multiple
people, can affect visual features. Model inputs and labels describe public
videos and attempts in this sample.

See [LONGITUDINAL.md](LONGITUDINAL.md) for the video-by-video and weekly experiments.

See [TWO_STUDIES.md](TWO_STUDIES.md) for the two main research runs and their outputs.
