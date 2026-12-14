"""Posting-only suite, which runs from the manifests."""
from experiments import ModelSpec


MODELS = {"posting": ModelSpec(("posting",))}
