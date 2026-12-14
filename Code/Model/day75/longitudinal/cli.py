"""Run a dated label audit or train a longitudinal experiment."""
import argparse
import json
from pathlib import Path

import pandas as pd

from data import CHANNEL_ROOT, MODEL_DIR
from embeddings import DEFAULT_ENCODER, load_sentence_encoder
from longitudinal.dataset import anchor_rows, load_uploads
from longitudinal.evaluation import evaluate_dynamic
from longitudinal.inputs import comparison_inputs
from reporting import write_report
from tracking import progress_reporter, tracking_run


def observation_date(value):
    try:
        date = pd.Timestamp(value)
        if date.strftime("%Y-%m-%d") == value:
            return date
    except (ValueError, TypeError):
        pass
    raise argparse.ArgumentTypeError("Use a confirmed observation date in YYYY-MM-DD format.")


def main(task):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observed-through", required=True, type=observation_date,
                        help="Last date through which all included channels were collected.")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--split-dir", type=Path, default=MODEL_DIR / "Dataset Split")
    parser.add_argument("--channel-root", type=Path, default=CHANNEL_ROOT)
    parser.add_argument("--suite", choices=["posting", "text", "all"], default="posting")
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--mlp", action="store_true", help="Also try a small MLP on posting and text change.")
    parser.add_argument("--sentence-model", default=DEFAULT_ENCODER)
    parser.add_argument("--sentence-device", default="cpu")
    parser.add_argument("--outer-folds", type=int, default=4)
    parser.add_argument("--inner-folds", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--frame-stride", type=int, default=10)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-age-days", type=int, default=75)
    parser.add_argument("--weeks", type=int, nargs="+", default=[1, 2, 3, 4])
    parser.add_argument("--events", type=Path, help="Reviewed event/censoring CSV. Required for stopping.")
    parser.add_argument("--wandb-mode", choices=["disabled", "offline", "online"], default="disabled")
    parser.add_argument("--wandb-project", default="75hard-day75")
    parser.add_argument("--wandb-entity")
    parser.add_argument("--wandb-name")
    options = parser.parse_args()
    options.task = task
    if task == "stopping" and options.events is None:
        parser.error("--events is required for the stopping experiment.")
    if task == "upload" and options.events is not None:
        parser.error("--events is only used for weekly completion and stopping.")
    if task != "weekly" and options.weeks != [1, 2, 3, 4]:
        parser.error("--weeks is only used for weekly completion.")
    if min(options.inner_folds, options.outer_folds) < 2 or min(options.frame_stride, options.workers) < 1:
        parser.error("Use at least two folds and a positive frame stride and worker count.")
    if not 1 <= options.max_age_days <= 75 or any(week < 1 or week > 10 for week in options.weeks):
        parser.error("Use an upload age from 1 to 75 days and weekly checkpoints from 1 to 10.")
    options.weeks = sorted(set(options.weeks))
    if options.mlp and options.suite == "posting":
        parser.error("--mlp requires --suite text or --suite all.")
    if options.output.exists():
        parser.error("Choose a fresh output directory.")
    run_experiment(options)


def run_experiment(options):
    attempts, uploads = load_uploads(options.split_dir, options.observed_through)
    anchors = anchor_rows(attempts, uploads, options)
    usable = anchors[anchors.status.eq("eligible")].copy()
    usable["label"] = usable.label.astype(int)
    options.output.mkdir(parents=True, exist_ok=False)
    anchors.to_csv(options.output / "anchors.csv", index=False)
    audit = {"task": options.task, "observed_through": str(options.observed_through.date()),
             "status_counts": anchors.status.value_counts().to_dict(),
             "eligible_attempts": int(usable.attempt_id.nunique()),
             "eligible_creators": int(usable.creator_id.nunique()),
             "eligible_rows_by_label": usable.label.value_counts().to_dict()}
    report_audit(options, audit)
    if options.audit_only:
        return
    if usable.label.nunique() != 2:
        raise ValueError("The eligible labels need both classes. See audit.json.")
    config = {key: getattr(options, key) for key in (
        "task", "suite", "mlp", "seed", "outer_folds", "inner_folds", "weeks",
        "sentence_model", "sentence_device", "frame_stride", "max_age_days")}
    encoder = (load_sentence_encoder(options.sentence_model, options.sentence_device)
               if options.suite != "posting" else None)
    with tracking_run(options, config=config) as run:
        table, columns, missing = comparison_inputs(usable, uploads, options, progress_reporter(run), encoder)
        audit.update(matched_rows=len(table), matched_creators=int(table.creator_id.nunique()),
                     matched_attempts=int(table.attempt_id.nunique()),
                     matched_rows_by_label=table.label.value_counts().to_dict())
        if options.suite == "text":
            audit["rows_without_modality"] = {"has_sentence": missing["has_sentence"]}
        elif options.suite == "all":
            audit["rows_without_modality"] = missing
        report_audit(options, audit)
        if table.label.nunique() != 2:
            raise ValueError("The matched analysis cohort needs both classes. See audit.json.")
        metrics, summary, predictions, sweep = evaluate_dynamic(table, columns, options, run)
        for name, data in (("fold_metrics", metrics), ("summary", summary),
                           ("oof_predictions", predictions), ("sweep", sweep)):
            data.to_csv(options.output / f"{name}.csv", index=False)
        if run is not None:
            import wandb
            overall = summary[summary.checkpoint.eq("all") & summary.weighting.eq("creator")]
            chart = wandb.Table(dataframe=overall[["model", "mean_delta_auc_vs_posting"]])
            run.log({"results/summary": wandb.Table(dataframe=summary),
                     "results/sweep": wandb.Table(dataframe=sweep),
                     "results/gain_vs_posting": wandb.plot.bar(
                         chart, "model", "mean_delta_auc_vs_posting", title="Creator-weighted ROC AUC gain")})
            no_return = "mean_negative_average_precision"
            if options.task == "upload":
                data = wandb.Table(dataframe=overall[["model", no_return]])
                run.log({"results/no_return_average_precision": wandb.plot.bar(
                    data, "model", no_return, title="Creator-weighted average precision for seven-day gaps")})
        definitions = {
            "upload": "Positive = another same-attempt upload in the next seven days. "
                      "Negative = seven observed days without such an upload.",
            "weekly": "Positive = documented Day 75 completion. Negative = explicit stop, restart, "
                      "or assumed noncompletion (no_explicit_stopping_acknowledgment). "
                      "Attempts still participating at their last video are excluded.",
            "stopping": "Positive = documented stop or restart during the next week while at risk.",
        }
        write_report(
            options.output, "Longitudinal YouTube prediction",
            [definitions[options.task],
             f"Observation ends {options.observed_through.date()}. "
             f"The matched cohort has {len(table)} rows, {table.attempt_id.nunique()} attempts, "
             f"{table.creator_id.nunique()} creators, and {int(table.label.sum())} positive rows.",
             "Each evaluation fold holds out entire creators. Row-weighted and creator-weighted "
             "scores use the same predictions."],
            summary, metrics, ["checkpoint", "weighting"], run,
        )
    print(summary[summary.checkpoint.eq("all")].round(3).to_string(index=False), flush=True)


def report_audit(options, audit):
    message = json.dumps(audit, indent=2)
    (options.output / "audit.json").write_text(message + "\n")
    print(message, flush=True)
