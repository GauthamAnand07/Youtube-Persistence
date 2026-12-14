"""Model and input selections for the Day 75 experiment suites."""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ModelSpec:
    modalities: tuple[str, ...]
    estimator: Literal["logistic", "mlp"] = "logistic"
