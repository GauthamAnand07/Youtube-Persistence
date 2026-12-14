"""Logistic regression classifier and its regularization search space."""
from sklearn.linear_model import LogisticRegression


def build_logistic():
    return LogisticRegression(max_iter=2000), {"logisticregression__C": [0.01, 0.1, 1.0, 10.0]}
