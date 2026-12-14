"""Tune dynamic predictors on development creators and score paired folds."""
import json

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from threadpoolctl import threadpool_limits

from evaluation import grouped_folds
from experiments import ModelSpec
from models.search import model_search


def models_for(suite, mlp):
    models = {"posting": ModelSpec(("posting",))}
    if suite != "posting":
        models.update({
            "posting_latest_text": ModelSpec(("posting", "sentence")),
            "posting_text_change": ModelSpec(("posting", "sentence", "sentence_change")),
        })
    if suite == "all":
        models.update({
            "posting_face_change": ModelSpec(("posting", "face", "face_change")),
            "posting_pose_change": ModelSpec(("posting", "pose", "pose_change")),
        })
    if mlp:
        models["posting_text_change_mlp"] = ModelSpec(
            ("posting", "sentence", "sentence_change"), estimator="mlp")
    return models


def score_rows(rows, prediction_columns, fold, checkpoint):
    outputs = []
    # Weight totals are equal across creators within this evaluation subset.
    weights = 1 / rows.groupby("creator_id")["creator_id"].transform("size")
    for name in prediction_columns:
        probability = rows[name]
        y = rows.label
        both = y.nunique() == 2
        for weighting, weight in (("row", None), ("creator", weights)):
            outputs.append({
                "fold": fold, "checkpoint": checkpoint, "model": name, "weighting": weighting,
                "rows": len(rows), "creators": rows.creator_id.nunique(), "positives": int(y.sum()),
                "roc_auc": roc_auc_score(y, probability, sample_weight=weight) if both else np.nan,
                "average_precision": average_precision_score(y, probability, sample_weight=weight) if both else np.nan,
                "negative_average_precision": (
                    average_precision_score(1 - y, 1 - probability, sample_weight=weight) if both else np.nan
                ),
                "brier": brier_score_loss(y, probability, sample_weight=weight, pos_label=1),
            })
    return outputs


def evaluate_dynamic(table, columns, options, run):
    models = models_for(options.suite, options.mlp)
    folds = grouped_folds(table, options.outer_folds, options.seed)
    metrics, predictions, sweep = [], [], []
    for fold, (train_ids, val_ids) in enumerate(folds, 1):
        train, val = table.iloc[train_ids], table.iloc[val_ids]
        assert set(train.creator_id).isdisjoint(val.creator_id)
        inner = grouped_folds(train, options.inner_folds, options.seed + fold)
        print(f"Fold {fold}/{len(folds)} · {len(train)} train and {len(val)} validation rows", flush=True)
        columns_to_save = ["anchor_id", "attempt_id", "creator_id", "anchor_date", "age_days", "label"]
        pred = val[columns_to_save].copy().assign(fold=fold, prevalence=float(train.label.mean()))
        for name, spec in models.items():
            print(f"  Tuning {name}", flush=True)
            grid = model_search(spec, columns, inner, options.seed)
            with threadpool_limits(limits=1, user_api="blas"):
                grid.fit(train, train.label)
            pred[name] = grid.predict_proba(val)[:, 1]
            for index, params in enumerate(grid.cv_results_["params"]):
                sweep.append({
                    "fold": fold, "model": name, "params": json.dumps(params),
                    "mean_inner_roc_auc": grid.cv_results_["mean_test_score"][index],
                    "selected": index == grid.best_index_,
                })

        names = ["prevalence", *models]
        scored = score_rows(pred, names, fold, "all")
        if options.task != "upload":
            for age, checkpoint in pred.groupby("age_days", sort=True):
                scored.extend(score_rows(checkpoint, names, fold, f"day_{age}"))
        metrics.extend(scored)
        predictions.append(pred)
        if run is not None:
            run.log({"fold": fold, **{
                f"creator_roc_auc/{row['model']}": row["roc_auc"]
                for row in scored if row["checkpoint"] == "all" and row["weighting"] == "creator"
            }})

    metrics = pd.DataFrame(metrics)
    keys = ["fold", "checkpoint", "weighting"]
    posting = metrics.loc[metrics.model.eq("posting"), [*keys, "roc_auc"]]
    metrics = metrics.merge(posting.rename(columns={"roc_auc": "posting_auc"}), on=keys,
                            validate="many_to_one")
    metrics["delta_auc_vs_posting"] = metrics.roc_auc - metrics.pop("posting_auc")
    summary = metrics.groupby(["checkpoint", "weighting", "model"], as_index=False).agg(
        mean_roc_auc=("roc_auc", "mean"), roc_auc_folds=("roc_auc", "count"),
        mean_average_precision=("average_precision", "mean"),
        mean_negative_average_precision=("negative_average_precision", "mean"),
        mean_brier=("brier", "mean"),
        mean_delta_auc_vs_posting=("delta_auc_vs_posting", "mean"))
    return metrics, summary, pd.concat(predictions, ignore_index=True), pd.DataFrame(sweep)
