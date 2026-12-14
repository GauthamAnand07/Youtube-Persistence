# Sentence encoder setup and preflight

An error at `PipelineIdentityLayer(nn.Identity)` during import is
consistent with Transformers skipping its PyTorch imports when the
installed runtime is unsupported or unavailable. Inspect the versions in
the same environment that runs training.

```bash
python -m pip show torch transformers sentence-transformers
```

The default Day 75 encoder runs on CPU. To keep the existing video
environment available for prior workloads, create a dedicated environment.
Run from the repository root on pastoral.

```bash
conda create -n day75-nlp python=3.12 pip -y
conda activate day75-nlp
python -m pip install 'torch>=2.6' --index-url https://download.pytorch.org/whl/cpu
python -m pip install pandas scikit-learn sentence-transformers wandb
python -m pip check
python Code/Model/day75/embeddings.py
```

The last command loads the actual model and encodes a sample caption with
the same code as training. Expect `Sentence encoder ready · 384 dimensions`
for the default MiniLM model. The first load may need access to Hugging Face.
If pastoral cannot access the Hub, use an existing local model checkpoint
with `--sentence-model /path/to/model` in both the check and the training command.

The neural and longitudinal content entry points perform the same preflight
before feature extraction and W&B initialization. If the standalone check
fails, keep its package versions and error line to diagnose the environment.
Posting-only, visual, and TF-IDF baselines can run without this encoder.

Set up W&B login on pastoral if needed and retry the full command in
[TWO_STUDIES.md](TWO_STUDIES.md). If a previous run created its output
directory, use a new directory so the earlier outputs are preserved.
