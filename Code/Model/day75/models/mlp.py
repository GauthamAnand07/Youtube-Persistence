"""Small neural classifier and its width and L2 search space."""
from sklearn.neural_network import MLPClassifier


def build_mlp(seed):
    return MLPClassifier(solver="lbfgs", max_iter=500, random_state=seed), {
        "mlpclassifier__hidden_layer_sizes": [(16,), (32,)],
        "mlpclassifier__alpha": [0.01, 0.1],
    }
