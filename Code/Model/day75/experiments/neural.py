"""Matched tests for frozen sentence embeddings and neural fusion."""
from experiments import ModelSpec
from experiments.baselines import MODELS as BASELINE_MODELS


FUSION_INPUTS = ("posting", "visual", "sentence")
MODELS = {
    **BASELINE_MODELS,
    "sentence_logistic": ModelSpec(("sentence",)),
    "posting_plus_sentence": ModelSpec(("posting", "sentence")),
    "sentence_fusion_logistic": ModelSpec(FUSION_INPUTS),
    "sentence_fusion_mlp": ModelSpec(FUSION_INPUTS, estimator="mlp"),
}
