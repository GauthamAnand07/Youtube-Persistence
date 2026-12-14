"""Single-modality and early-fusion baselines on a shared cohort."""
from experiments import ModelSpec
from experiments.posting import MODELS as POSTING_MODELS


MODELS = {
    **POSTING_MODELS,
    "transcript": ModelSpec(("transcript",)),
    "visual": ModelSpec(("visual",)),
    "posting_plus_transcript": ModelSpec(("posting", "transcript")),
    "posting_plus_openface": ModelSpec(("posting", "face")),
    "posting_plus_openpose": ModelSpec(("posting", "pose")),
    "posting_plus_visual": ModelSpec(("posting", "visual")),
    "early_fusion": ModelSpec(("posting", "transcript", "visual")),
}
LATE_FUSION_INPUTS = ("posting", "transcript", "visual")
