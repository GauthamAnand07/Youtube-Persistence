"""Command-line options shared by the Day 75 training scripts."""
import argparse
from pathlib import Path

from data import CHANNEL_ROOT, MODEL_DIR
from embeddings import DEFAULT_ENCODER, load_sentence_encoder
from experiments.baselines import LATE_FUSION_INPUTS, MODELS as BASELINE_MODELS
from experiments.neural import MODELS as NEURAL_MODELS
from experiments.posting import MODELS as POSTING_MODELS
from tracking import tracking_run
from training import train_experiments


def parse_args(experiment, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--channel-root", type=Path, default=CHANNEL_ROOT)
    parser.add_argument("--split-dir", type=Path, default=MODEL_DIR / "Dataset Split")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cutoffs", type=int, nargs="+", default=[7])
    parser.add_argument("--window-origin", choices=["manifest", "first-upload"], default="manifest",
                        help="Anchor the window to the manifest start or first assigned upload.")
    parser.add_argument("--outer-folds", type=int, default=4)
    parser.add_argument("--inner-folds", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--frame-stride", type=int, default=10)
    parser.add_argument("--workers", type=int, default=4)
    if experiment is None:
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--posting-only", action="store_true")
        mode.add_argument("--sentence-embeddings", action="store_true",
                          help="Add frozen transcript embeddings and a small fusion MLP.")
    else:
        parser.set_defaults(posting_only=experiment == "posting", sentence_embeddings=experiment == "neural")
    if experiment in (None, "neural"):
        parser.add_argument("--sentence-model", default=DEFAULT_ENCODER,
                            help="Sentence Transformer model ID or local model directory.")
        parser.add_argument("--sentence-device", default="cpu", help="Inference device, e.g. cpu or cuda.")
    else:
        parser.set_defaults(sentence_model=DEFAULT_ENCODER, sentence_device="cpu")
    parser.add_argument("--wandb-mode", choices=["disabled", "offline", "online"], default="disabled")
    parser.add_argument("--wandb-project", default="75hard-day75")
    parser.add_argument("--wandb-entity", help="W&B account or team for the project.")
    parser.add_argument("--wandb-name", help="Display name for this W&B run.")
    options = parser.parse_args()
    if not all(1 <= day < 75 for day in options.cutoffs):
        parser.error("cutoffs must be between 1 and 74.")
    if min(options.outer_folds, options.inner_folds) < 2:
        parser.error("each cross-validation loop requires at least two folds.")
    if min(options.frame_stride, options.workers) < 1:
        parser.error("frame stride and workers must be positive.")
    return options


def main(experiment=None, description=None):
    options = parse_args(experiment, description)
    if options.output.exists():
        raise SystemExit(f"Output directory already exists: {options.output}. Choose a fresh --output.")
    if options.posting_only:
        model_specs, fusion_inputs = POSTING_MODELS, ()
    elif options.sentence_embeddings:
        model_specs, fusion_inputs = NEURAL_MODELS, LATE_FUSION_INPUTS
    else:
        model_specs, fusion_inputs = BASELINE_MODELS, LATE_FUSION_INPUTS
    encoder = (load_sentence_encoder(options.sentence_model, options.sentence_device)
               if options.sentence_embeddings else None)
    with tracking_run(options) as run:
        train_experiments(options, model_specs, fusion_inputs, run, encoder)
