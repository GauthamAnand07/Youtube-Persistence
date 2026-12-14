"""Generate readable, paired model comparisons from held-out fold metrics."""
from pathlib import Path

import pandas as pd


MODEL_INFO = {
    "prevalence": ("Constant score", "Training-fold outcome rate", "Gives a reference without individual features."),
    "posting": ("Logistic regression", "Upload counts, timing and gaps", "How much does posting behavior alone tell us?"),
    "transcript": ("Logistic regression", "TF-IDF caption words and word pairs", "Can language predict completion on its own?"),
    "visual": ("Logistic regression", "Pooled OpenFace and OpenPose", "Can visual summaries predict completion on their own?"),
    "posting_plus_transcript": ("Logistic regression", "Posting + TF-IDF captions", "Do caption words add to posting history?"),
    "posting_plus_openface": ("Logistic regression", "Posting + pooled OpenFace", "Do facial action units, gaze and head pose add value?"),
    "posting_plus_openpose": ("Logistic regression", "Posting + pooled OpenPose", "Do elbow and knee angle summaries add value?"),
    "posting_plus_visual": ("Logistic regression", "Posting + pooled face and pose", "Do the two visual sources jointly add value?"),
    "early_fusion": ("Logistic regression", "Posting + TF-IDF + face and pose", "Does pooling all feature groups improve the ranking?"),
    "late_fusion": ("Equal-weight average", "Posting, transcript and visual probabilities", "Does averaging independently trained models help?"),
    "sentence_logistic": ("Logistic regression", "Frozen MiniLM embeddings", "How do sentence embeddings compare with TF-IDF alone?"),
    "posting_plus_sentence": ("Logistic regression", "Posting + frozen MiniLM embeddings", "Do embeddings add to posting, compared with TF-IDF?"),
    "sentence_fusion_logistic": ("Logistic regression", "Posting + frozen MiniLM + face and pose", "Linear classifier for the matched neural comparison."),
    "sentence_fusion_mlp": ("One-hidden-layer MLP", "Posting + frozen MiniLM + face and pose", "Does a hidden layer help with identical inputs?"),
    "posting_latest_text": ("Logistic regression", "Posting history + latest MiniLM embedding", "Does the latest video's language add value?"),
    "posting_text_change": ("Logistic regression", "Posting + latest embedding + distance from earlier text", "Does within-attempt language change add value?"),
    "posting_face_change": ("Logistic regression", "Posting + current face features + differences from earlier videos", "Does a shift in OpenFace features add value?"),
    "posting_pose_change": ("Logistic regression", "Posting + current pose angles + differences from earlier videos", "Does a shift in OpenPose features add value?"),
    "posting_text_change_mlp": ("One-hidden-layer MLP", "Posting + latest embedding + distance from earlier text", "Does a hidden layer help with identical inputs?"),
}

EXTRA_PAIRS = (
    ("sentence_logistic", "transcript"),
    ("posting_plus_sentence", "posting_plus_transcript"),
    ("sentence_fusion_logistic", "posting_plus_sentence"),
    ("sentence_fusion_mlp", "sentence_fusion_logistic"),
    ("posting_text_change", "posting_latest_text"),
    ("posting_text_change_mlp", "posting_text_change"),
)


def model_guide(models):
    return pd.DataFrame.from_records(
        [(name, *MODEL_INFO[name]) for name in models],
        columns=["model", "classifier", "inputs", "question"],
    )


def paired_comparisons(folds, scopes):
    keys = [*scopes, "fold"]
    names = set(folds.model)
    models = [(name, "posting") for name in folds.model.unique()
              if name not in {"posting", "prevalence"}]
    models.extend(pair for pair in EXTRA_PAIRS if set(pair) <= names)
    metrics = ["roc_auc"]
    if "negative_average_precision" in folds:
        metrics.append("negative_average_precision")
    comparisons = []
    for model, reference in models:
        target = folds.loc[folds.model.eq(model), keys + metrics]
        baseline = folds.loc[folds.model.eq(reference), keys + metrics]
        paired = target.merge(baseline, on=keys, validate="one_to_one", suffixes=("", "_reference"))
        if paired.empty:
            continue
        for metric in metrics:
            paired["delta"] = paired[metric] - paired[f"{metric}_reference"]
            changes = paired.groupby(scopes, as_index=False).agg(
                mean_delta=("delta", "mean"), min_delta=("delta", "min"), max_delta=("delta", "max"),
                folds_better=("delta", lambda values: int((values > 1e-12).sum())),
                scored_folds=("delta", "count"),
            )
            comparisons.append(changes.assign(model=model, reference=reference, metric=metric))
    columns = [*scopes, "model", "reference", "metric", "mean_delta", "min_delta",
               "max_delta", "folds_better", "scored_folds"]
    if comparisons:
        return pd.concat(comparisons, ignore_index=True)[columns]
    return pd.DataFrame(columns=columns)


def markdown_table(frame):
    def cell(value):
        if pd.isna(value):
            return "—"
        if isinstance(value, float):
            return f"{value:.3f}"
        return str(value).replace("|", r"\|").replace("\n", " ")

    headings = [column.replace("_", " ") for column in frame.columns]
    lines = ["| " + " | ".join(headings) + " |", "| " + " | ".join(["---"] * len(headings)) + " |"]
    lines.extend("| " + " | ".join(cell(value) for value in row) + " |"
                 for row in frame.itertuples(index=False, name=None))
    return "\n".join(lines)


def write_report(output: Path, title, context, summary, folds, scopes, run):
    guide = model_guide(summary.model.unique())
    comparisons = paired_comparisons(folds, scopes)
    guide.to_csv(output / "model_guide.csv", index=False)
    comparisons.to_csv(output / "paired_comparisons.csv", index=False)
    comparison_rows = comparisons
    if "checkpoint" in scopes:
        # Keep the Markdown overview compact. CSV and W&B include each checkpoint.
        comparison_rows = comparisons[
            comparisons.checkpoint.eq("all") & comparisons.weighting.eq("creator")]
    context = "\n".join(f"- {line}" for line in context)
    comparison_text = (markdown_table(comparison_rows) if len(comparison_rows)
                       else "This run contains the posting reference and prevalence score.")
    (output / "REPORT.md").write_text(
        f"# {title}\n\n{context}\n\n"
        "## Models and what they test\n\n" + markdown_table(guide) + "\n\n"
        "## Held-out scores\n\n" + markdown_table(summary) + "\n\n"
        "## Paired comparisons\n\n"
        "Each difference compares scores from the same held-out fold. Positive values favor "
        "the first model. The range is across folds and describes stability.\n\n"
        + comparison_text + "\n\n"
        "ROC AUC measures ranking. Negative average precision focuses on the negative outcome, "
        "such as a seven-day gap for the continuation task. Fold means summarize development "
        "evaluation on held-out creators. Treat the estimates as exploratory.\n",
        encoding="utf-8",
    )
    if run is not None:
        import wandb

        payload = {"interpretation/model_guide": wandb.Table(dataframe=guide)}
        if len(comparisons):
            payload["interpretation/paired_comparisons"] = wandb.Table(dataframe=comparisons)
        run.log(payload)
