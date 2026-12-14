"""Shared training orchestration and result file output."""
import json
from time import monotonic

import pandas as pd

from data import attempt_table, load_window_inputs
from evaluation import evaluate, summarize_window
from reporting import write_report
from tracking import log_window, progress_reporter


def train_experiments(options, model_specs, fusion_inputs, run, encoder):
    started = monotonic()
    cutoffs = sorted(set(options.cutoffs))
    print(f"Loading development manifests for upload windows {cutoffs}", flush=True)
    attempts, videos = load_window_inputs(options, max(cutoffs), progress_reporter(run), encoder)
    options.output.mkdir(parents=True, exist_ok=False)
    audit = {"settings": vars(options), "windows": {}}
    results, summaries = [], []
    for cutoff in cutoffs:
        window = videos[videos["relative_day"] <= cutoff]
        table, coverage, columns_by_modality = attempt_table(attempts, window, not options.posting_only)
        audit["windows"][cutoff] = coverage
        (options.output / "cohort.json").write_text(json.dumps(audit, indent=2, default=str) + "\n")
        print(f"Day {cutoff}: {coverage['model_attempts']} attempts, {coverage['model_creators']} creators",
              flush=True)
        if table.empty:
            raise ValueError(f"Day {cutoff} has no eligible attempts. See cohort.json.")
        if run is not None:
            day = f"day_{cutoff}"
            run.define_metric(f"{day}/fold")
            run.define_metric(f"{day}/fold_metrics/*", step_metric=f"{day}/fold", step_sync=False)
            run.log({f"{day}/cohort/{key}": int(value) for key, value in coverage.items()
                     if not isinstance(value, dict)})
        fold_metrics, predictions, grid = evaluate(
            table, columns_by_modality, cutoff, options, model_specs, fusion_inputs, run
        )
        paired, summary = summarize_window(fold_metrics)
        results.append((paired, predictions, grid))
        summaries.append(summary)
        if run is not None:
            log_window(run, cutoff, summary, grid)

    fold_metrics, predictions, grid = [pd.concat(parts, ignore_index=True) for parts in zip(*results)]
    summary = pd.concat(summaries, ignore_index=True)
    fold_metrics.to_csv(options.output / "fold_metrics.csv", index=False)
    summary.to_csv(options.output / "summary.csv", index=False)
    predictions.to_csv(options.output / "oof_predictions.csv", index=False)
    grid.to_csv(options.output / "sweep.csv", index=False)
    cohort = [
        f"Day {cutoff}: {coverage['model_attempts']} attempts, {coverage['model_creators']} creators; "
        f"outcomes {coverage['model_outcomes']}."
        for cutoff, coverage in audit["windows"].items()
    ]
    origin = ("first assigned upload date" if options.window_origin == "first-upload"
              else "retrospective manifest estimate of challenge start")
    write_report(
        options.output, "Early uploads and documented Day 75 completion",
        [f"Window starts at the {origin}.",
         "Documented Day 75 completion is positive. Explicit quits, restarts, and attempts labeled "
         "no_explicit_stopping_acknowledgment are negative. That last category is coded as "
         "assumed noncompletion. Attempts still participating at their last video are excluded.",
         "All inputs and model comparisons share creator-grouped folds within each cutoff. "
         "Hyperparameters are selected in inner folds.",
         *cohort],
        summary, fold_metrics, ["cutoff"], run,
    )
    print(f"Finished in {monotonic() - started:.1f}s · results in {options.output}", flush=True)
    print(summary[["cutoff", "model", "mean_roc_auc", "mean_delta_roc_auc_vs_posting"]]
          .round(3).to_string(index=False))
