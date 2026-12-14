"""Run-level experiment tracking for aggregate Day 75 results."""
from contextlib import contextmanager
from time import monotonic


@contextmanager
def tracking_run(options, config=None):
    if options.wandb_mode == "disabled":
        yield None
        return
    try:
        import wandb
    except ImportError as error:
        raise SystemExit("Install W&B in this environment with python -m pip install wandb.") from error

    if config is None:
        config = {name: getattr(options, name) for name in (
            "cutoffs", "seed", "outer_folds", "inner_folds", "frame_stride", "workers", "posting_only", "window_origin"
        )}
        if options.sentence_embeddings:
            config.update(sentence_embeddings=True, sentence_model=options.sentence_model,
                          sentence_device=options.sentence_device)
    print(f"Starting W&B in {options.wandb_mode} mode for {options.wandb_project}.", flush=True)
    with wandb.init(
        project=options.wandb_project, entity=options.wandb_entity, name=options.wandb_name,
        mode=options.wandb_mode, config=config, settings=wandb.Settings(console="off"),
    ) as run:
        location = run.url if options.wandb_mode == "online" else run.dir
        print(f"W&B run {run.name} · {location}", flush=True)
        yield run


def progress_reporter(run):
    started = monotonic()
    description = {"channels_indexed": "Indexing channel folders",
                   "videos_extracted": "Reading transcript, OpenFace and OpenPose features",
                   "captions_embedded": "Encoding captions with Sentence Transformers"}

    def report(stage, count, total):
        elapsed = round(monotonic() - started)
        print(f"[{elapsed}s] {description[stage]} · {count}/{total}", flush=True)
        if run is not None:
            run.log({f"progress/{stage}": count, f"progress/{stage}_total": total,
                     "progress/elapsed_seconds": elapsed})

    return report


def log_window(run, cutoff, summary, grid):
    """Publish aggregate results and the local inner-CV grid to one run."""
    import wandb

    day = f"day_{cutoff}"
    auc = "mean_roc_auc"
    gain = "mean_delta_roc_auc_vs_posting"
    run.log({
        f"{day}/roc_auc_by_model": wandb.plot.bar(
            wandb.Table(dataframe=summary[["model", auc]]),
            "model", auc, title=f"Day {cutoff} · Held-out ROC AUC"),
        f"{day}/gain_vs_posting": wandb.plot.bar(
            wandb.Table(dataframe=summary[["model", gain]]),
            "model", gain, title=f"Day {cutoff} · ROC AUC gain over posting"),
        f"{day}/model_comparison": wandb.Table(dataframe=summary),
        f"{day}/hyperparameter_grid": wandb.Table(dataframe=grid),
    })
