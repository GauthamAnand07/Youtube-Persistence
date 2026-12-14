"""Fit preprocessing inside each grid-search training fold."""
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from models.logistic import build_logistic
from models.mlp import build_mlp


def model_search(spec, columns_by_modality, folds, seed):
    transforms = []
    estimator, grid = build_mlp(seed) if spec.estimator == "mlp" else build_logistic()
    for modality in spec.modalities:
        if modality == "transcript":
            transforms.append(("text", TfidfVectorizer(max_features=5000, sublinear_tf=True),
                               "caption"))
            grid["columntransformer__text__ngram_range"] = [(1, 1), (1, 2)]
        else:
            columns = columns_by_modality[modality]
            numeric = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                    StandardScaler())
            transforms.append((modality, numeric, columns))
    pipeline = make_pipeline(ColumnTransformer(transforms), estimator)
    return GridSearchCV(pipeline, grid, cv=folds, scoring="roc_auc", error_score="raise")
