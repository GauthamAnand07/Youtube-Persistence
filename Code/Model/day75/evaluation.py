"""Run nested creator-grouped cross-validation and score each model."""
import json
from time import monotonic

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.metrics import average_precision_score, balanced_accuracy_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from threadpoolctl import threadpool_limits

from models.search import model_search


METRICS = ("roc_auc", "average_precision", "balanced_accuracy")


def grouped_folds(table, requested, seed):
    y, groups = table["label"], table["creator_id"]
    max_folds = min(requested, *(groups[y == label].nunique() for label in (0, 1)))
    for count in range(max_folds, 1, -1):
        for offset in range(30):
            folds = list(StratifiedGroupKFold(
                n_splits=count, shuffle=True, random_state=seed + offset
            ).split(table, y, groups))
            if all(y.iloc[train].nunique() == y.iloc[test].nunique() == 2 for train, test in folds):
                return folds
    raise ValueError("Too few creators per outcome for grouped cross-validation.")


def scores(y, probability):
    return {"roc_auc": roc_auc_score(y, probability),
            "average_precision": average_precision_score(y, probability),
            "balanced_accuracy": balanced_accuracy_score(y, probability > 0.5)}


def evaluate(table, columns_by_modality, cutoff, options, model_specs, fusion_inputs, run):
    y = table["label"]
    predictions, metrics, search_results = [], [], []
    folds = grouped_folds(table, options.outer_folds, options.seed)
    for fold, (train_index, test_index) in enumerate(folds, start=1):
        train, validation = table.iloc[train_index], table.iloc[test_index]
        train_y, val_y = y.iloc[train_index], y.iloc[test_index]
        inner = grouped_folds(train, options.inner_folds, options.seed + fold)
        fold_started = monotonic()
        print(f"Day {cutoff} · fold {fold}/{len(folds)} · {len(train)} train and "
              f"{len(validation)} validation attempts", flush=True)
        dummy = DummyClassifier(strategy="prior").fit(train, train_y)
        probabilities = {"prevalence": dummy.predict_proba(validation)[:, 1]}
        for name, spec in model_specs.items():
            search = model_search(spec, columns_by_modality, inner, options.seed)
            print(f"  Tuning {name} with {len(inner)} inner folds", flush=True)
            if spec.estimator == "mlp":
                with threadpool_limits(limits=1, user_api="blas"):
                    search.fit(train, train_y)
            else:
                search.fit(train, train_y)
            print(f"    Best inner ROC AUC {search.best_score_:.3f} · {search.best_params_}", flush=True)
            probabilities[name] = search.predict_proba(validation)[:, 1]
            for params, mean, std, rank in zip(*(search.cv_results_[key] for key in
                    ("params", "mean_test_score", "std_test_score", "rank_test_score"))):
                search_results.append({
                    "cutoff": cutoff, "fold": fold, "model": name,
                    "params": json.dumps(params), "mean_inner_roc_auc": mean,
                    "std_inner_roc_auc": std, "rank": rank, "selected": params == search.best_params_,
                    "inner_folds": len(inner),
                })
        if fusion_inputs:
            probabilities["late_fusion"] = np.mean([probabilities[name] for name in fusion_inputs], axis=0)
        prediction = validation[["attempt_id", "creator_id", "outcome_label", "label"]].copy()
        prediction = prediction.assign(cutoff=cutoff, fold=fold)
        prefix = f"day_{cutoff}"
        fold_seconds = monotonic() - fold_started
        fold_log = {f"{prefix}/fold": fold, f"{prefix}/fold_metrics/seconds": fold_seconds}
        for name, probability in probabilities.items():
            model_scores = scores(val_y, probability)
            fold_log.update({f"{prefix}/fold_metrics/{name}/{key}": value for key, value in model_scores.items()})
            metrics.append({"cutoff": cutoff, "fold": fold, "model": name,
                            "n_attempts": len(validation), "n_positive": int(val_y.sum()),
                            **model_scores})
            prediction[name] = probability
        predictions.append(prediction)
        print(f"  Held-out posting ROC AUC {fold_log[f'{prefix}/fold_metrics/posting/roc_auc']:.3f} · "
              f"fold finished in {fold_seconds:.1f}s", flush=True)
        if run is not None:
            run.log(fold_log)
    return pd.DataFrame(metrics), pd.concat(predictions, ignore_index=True), pd.DataFrame(search_results)


def summarize_window(fold_metrics):
    reference = fold_metrics.loc[fold_metrics["model"].eq("posting"), ["cutoff", "fold", *METRICS]]
    paired = fold_metrics.merge(reference, on=["cutoff", "fold"], suffixes=("", "_posting"))
    deltas = [f"delta_{metric}_vs_posting" for metric in METRICS]
    for metric, delta in zip(METRICS, deltas):
        paired[delta] = paired[metric] - paired[f"{metric}_posting"]
    grouped = paired.groupby(["cutoff", "model"])
    aggregations = {f"mean_{col}": (col, "mean") for col in (*METRICS, *deltas)}
    aggregations["sd_fold_roc_auc"] = ("roc_auc", "std")
    summary = grouped.agg(**aggregations).reset_index()
    return paired.drop(columns=[f"{metric}_posting" for metric in METRICS]), summary
